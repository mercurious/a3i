#include <QDir>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLockFile>
#include <QProcess>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickWindow>
#include <QScreen>
#include <QStandardPaths>
#include <QTimer>
#include <sys/resource.h>

static QJsonArray geometry(QScreen *screen)
{
    const QRect g = screen->geometry();
    return {g.x(), g.y(), g.width(), g.height()};
}

static bool validView(const QJsonObject &v)
{
    static const QStringList phases{"consent", "opening", "ready", "listening", "working", "proposal", "stopped"};
    if (!phases.contains(v["phase"].toString()) || !v["enabled"].isBool() || !v["control"].isBool()
        || !v["shortcuts"].isObject() || !(v["geometry"].isNull() || v["geometry"].isArray()))
        return false;
    for (const auto key : {"mode", "heard", "message", "step", "proposal", "cache"})
        if (!v[key].isString()) return false;
    if (!QStringList{"", "ask", "act"}.contains(v["mode"].toString())) return false;
    for (const auto value : v["shortcuts"].toObject())
        if (!value.isString()) return false;
    if (v.contains("serial") && v["serial"].toInt(-1) < 0) return false;
    if (v["box"].isNull()) return v["phase"] != "proposal";
    const auto box = v["box"].toArray();
    const auto g = v["geometry"].toArray();
    if (box.size() != 4 || g.size() != 4 || v["serial"].toInt()) return false;
    for (const auto value : box)
        if (!value.isDouble() || value.toDouble() < 0) return false;
    return box[0].toDouble() < box[2].toDouble() && box[2].toDouble() <= g[2].toInt()
        && box[1].toDouble() < box[3].toDouble() && box[3].toDouble() <= g[3].toInt();
}

class Host : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantMap view MEMBER view NOTIFY viewChanged)
    Q_PROPERTY(QScreen *output MEMBER output NOTIFY outputChanged)
    Q_PROPERTY(bool single READ single NOTIFY screensChanged)
    Q_PROPERTY(bool duplicate MEMBER duplicate CONSTANT)
    Q_PROPERTY(bool offline MEMBER offline CONSTANT)

public:
    const bool duplicate, offline;
    QScreen *output = qGuiApp->primaryScreen();
    QVariantMap view{{"phase", "consent"}, {"enabled", false}, {"control", false}, {"mode", ""},
                     {"message", "Checking the local model…"}, {"cache", ""}, {"heard", ""},
                     {"step", ""}, {"proposal", ""}, {"shortcuts", QVariantMap{}}, {"dark", false}};

    Host(bool duplicate, bool offline) : duplicate(duplicate), offline(offline) {}
    bool single() const { return offline || qGuiApp->screens().size() == 1; }

    void attach(QQuickWindow *window)
    {
        strip = window;
        marker = strip->property("markerWindow").value<QQuickWindow *>();
        if (!marker) qFatal("Missing Wingsuit marker");
        connect(marker, &QQuickWindow::frameSwapped, this, [this] {
            if (!clearing) return;
            clearing = false;
            // Acknowledge the strip only after the transparent marker buffer.
            if (serial) strip->update();
        });
    }

    void start(bool preview)
    {
        strip->installEventFilter(this);
        connect(strip, &QWindow::visibleChanged, this, [this](bool visible) {
            if (!visible && !moving) send("close");
        });
        connect(strip, &QQuickWindow::frameSwapped, this, [this] {
            if (serial && !clearing && strip->isExposed()) {
                write({{"op", "painted"}, {"serial", serial}});
                serial = 0;
            }
        });
        connect(strip, SIGNAL(topEdgeChanged()), this, SLOT(layout()));
        connect(strip, &QWindow::widthChanged, this, &Host::layout);
        connect(strip, &QWindow::heightChanged, this, &Host::layout);
        for (auto *screen : qGuiApp->screens()) watch(screen);
        connect(qGuiApp, &QGuiApplication::screenAdded, this, [this](QScreen *screen) {
            watch(screen);
            emit screensChanged();
            layout();
        });
        connect(qGuiApp, &QGuiApplication::screenRemoved, this, [this](QScreen *screen) {
            if (screen == output) send("close");
            else {
                emit screensChanged();
                layout();
            }
        });
        connect(&child, &QProcess::started, this, &Host::layout);
        connect(&child, &QProcess::readyReadStandardOutput, this, &Host::readViews);
        connect(&child, &QProcess::readChannelFinished, this, [this] { send("close"); });
        connect(&child, &QProcess::finished, this, [](int status, QProcess::ExitStatus reason) {
            QCoreApplication::exit(reason == QProcess::NormalExit ? status : 1);
        });
        connect(&child, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
            if (error == QProcess::FailedToStart) QCoreApplication::exit(1);
            else send("close");
        });
        child.setWorkingDirectory(QCoreApplication::applicationDirPath());
        child.setStandardErrorFile(QProcess::nullDevice());
        QStringList args{"-B", "controller.py"};
        if (preview) args << "--preview";
        child.start("python3", args);
    }

    Q_INVOKABLE void send(const QString &op, const QString &value = {})
    {
        if (offline || duplicate || closing) return;
        if (op == "confirm" && (!marker->isExposed() || clearing)) return send("cancel");
        QJsonObject event{{"op", op}};
        if (op == "down") event["mode"] = value;
        if (op == "confirm") event["proposal"] = value;
        write(event);
        if (op == "close") {
            closing = true;
            serial = 0;
            child.closeWriteChannel();
            strip->hide();
            QTimer::singleShot(5000, &child, &QProcess::terminate);
            QTimer::singleShot(7000, &child, &QProcess::kill);
        }
    }

    void present(const QVariantMap &next)
    {
        if (next.value("box").typeId() == QMetaType::QVariantList || next.value("phase") == "consent") {
            clearing = false;
        } else if (view.value("box").typeId() == QMetaType::QVariantList) {
            clearing = true;
        }
        view = next;
        emit viewChanged();
        if (clearing) marker->update();
    }

    bool markerCleared() const { return !clearing; }

signals:
    void viewChanged();
    void outputChanged();
    void screensChanged();

private slots:
    void layout()
    {
        if (closing || child.state() != QProcess::Running) return;
        QJsonArray screens;
        for (auto *screen : qGuiApp->screens()) screens.append(geometry(screen));
        QJsonArray rect{strip->property("leftEdge").toInt(), strip->property("topEdge").toInt(),
                        strip->width(), strip->height()};
        const QJsonObject current{{"op", "layout"}, {"screens", screens}, {"strip", rect}};
        if (current != lastLayout) {
            lastLayout = current;
            write(current);
        }
    }

private:
    QQuickWindow *strip = nullptr;
    QQuickWindow *marker = nullptr;
    bool clearing = false;
    QProcess child;
    QJsonObject lastLayout;
    int serial = 0;
    bool closing = false;
    bool exposed = false;
    bool moving = false;

    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (object == strip && event->type() == QEvent::Expose) {
            if (exposed && !moving && !strip->isExposed()) send("close");
            exposed = strip->isExposed();
        }
        return false;
    }

    void watch(QScreen *screen)
    {
        connect(screen, &QScreen::geometryChanged, this, &Host::layout);
    }

    void write(const QJsonObject &message)
    {
        child.write(QJsonDocument(message).toJson(QJsonDocument::Compact) + '\n');
    }

    void readViews()
    {
        while (!closing && child.canReadLine()) {
            const auto v = QJsonDocument::fromJson(child.readLine(65537)).object();
            if (!validView(v)) return send("close");
            if (!v["geometry"].isNull()) {
                QScreen *match = nullptr;
                for (auto *screen : qGuiApp->screens()) {
                    if (geometry(screen) != v["geometry"].toArray()) continue;
                    if (match) return send("close");
                    match = screen;
                }
                if (!match) return send("close");
                if (output != match) {
                    // Layer Shell selects wl_output when the surface is
                    // created. A live binding alone won't move it.
                    moving = true;
                    strip->hide();
                    strip->destroy();
                    output = match;
                    emit outputChanged();
                    strip->setScreen(output);
                    strip->show();
                    moving = false;
                    QTimer::singleShot(2000, this, [this] {
                        if (!strip->isExposed()) send("close");
                    });
                }
            }
            present(v.toVariantMap());
            layout();
            serial = v["serial"].toInt();
            if (serial) strip->update();
        }
        if (child.bytesAvailable() > 65536) send("close");
    }
};

static int render(Host &host, QQuickWindow *window, const QString &path)
{
    if (!QDir().mkpath(path)) return 1;
    for (bool dark : {false, true}) {
        for (const QString state : {"consent", "disabled", "opening", "denied", "listening", "proposal", "stopped"}) {
            const bool proposal = state == "proposal";
            auto v = host.view;
            v["dark"] = dark;
            v["phase"] = state == "disabled" || state == "denied" ? "consent" : state;
            v["enabled"] = state != "disabled" && state != "opening";
            v["cache"] = "32 GiB";
            v["mode"] = state == "listening" ? "ask" : proposal ? "act" : "";
            v["control"] = true;
            v["shortcuts"] = QVariantMap{{"ask", "Meta+Alt+Space"}, {"act", "Meta+Alt+A"}, {"stop", "Meta+Alt+Esc"}};
            v["heard"] = proposal ? "Go there and turn it on" : "";
            v["step"] = proposal ? "Step 3 of 6 · Night Light · System Settings" : "";
            v["proposal"] = proposal ? "sample" : "";
            v["box"] = proposal ? QVariant(QVariantList{10, 200, 50, 230}) : QVariant{};
            v["message"] = state == "disabled" ? "Load a vision model in a3i"
                : state == "opening" ? "Checking global shortcuts…"
                : state == "denied" ? "Plasma did not grant global shortcuts. Control needs Stop. Try Share display."
                : state == "listening" ? "Listening"
                : proposal ? "Turn on Night Light for this display."
                : state == "stopped" ? "Stopped. I didn’t change the setting because the window moved. Open the display settings again and hold to ask where to find Night Light." : "";
            host.present(v);
            if (proposal || v["phase"] == "consent") {
                // The offscreen plugin does not enforce Wayland layer focus.
                window->requestActivate();
                QCoreApplication::processEvents();
                auto *button = window->findChild<QQuickItem *>(proposal ? "cancelButton"
                    : state == "disabled" ? "closeButton" : "shareButton");
                if (!button || !button->isEnabled()) return 1;
                button->forceActiveFocus(Qt::TabFocusReason);
                if (!button->hasActiveFocus()) return 1;
            }
            QEventLoop settle;
            QTimer::singleShot(60, &settle, &QEventLoop::quit);
            settle.exec();
            if (proposal || state == "stopped") {
                auto *marker = window->property("markerWindow").value<QQuickWindow *>();
                if (!marker->isExposed() || !host.markerCleared()) return 1;
                const auto outline = marker->grabWindow();
                if (outline.isNull() || !outline.hasAlphaChannel()) return 1;
                bool painted = false;
                for (int y = 0; y < outline.height(); ++y)
                    for (int x = 0; x < outline.width(); ++x)
                        painted |= qAlpha(outline.pixel(x, y)) != 0;
                if (painted != proposal) return 1;
            }
            const auto image = window->grabWindow();
            if (!image.save(QDir(path).filePath((dark ? "dark-" : "light-") + state + ".png"))) return 1;
        }
    }
    return 0;
}

int main(int argc, char **argv)
{
    const rlimit core{0, 0};
    if (setrlimit(RLIMIT_CORE, &core)) return 1;
    const bool offline = argc == 3 && QByteArray(argv[1]) == "--render";
    const bool preview = argc == 2 && QByteArray(argv[1]) == "--preview";
    if (argc != 1 && !offline && !preview) return 2;
    if (offline) {
        qputenv("QT_QPA_PLATFORM", "offscreen");
        qputenv("QT_QUICK_BACKEND", "software");
    }
    // Keep frameSwapped and the serial it acknowledges on the GUI thread.
    qputenv("QSG_RENDER_LOOP", "basic");
    QGuiApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);
    if (!offline && !app.platformName().startsWith("wayland")) return 1;
    QLockFile lock(QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation) + "/a3i-wingsuit.lock");
    lock.setStaleLockTime(0);
    const bool duplicate = !offline && !lock.tryLock();
    if (duplicate && lock.error() != QLockFile::LockFailedError) return 1;
    Host host(duplicate, offline);
    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("host", &host);
    engine.load(QUrl::fromLocalFile(app.applicationDirPath() + "/Wingsuit.qml"));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    if (!window) return 1;
    host.attach(window);
    window->show();
    if (offline) return render(host, window, QString::fromLocal8Bit(argv[2]));
    if (duplicate) {
        qInfo("Wingsuit is already open");
        QTimer::singleShot(1800, &app, &QCoreApplication::quit);
    } else {
        QTimer::singleShot(0, &host, [&] { host.start(preview); });
    }
    return app.exec();
}

#include "main.moc"
