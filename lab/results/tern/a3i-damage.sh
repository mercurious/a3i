Q=qdbus-qt6; $Q org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript a3idamage >/dev/null 2>&1
s(){ awk '$NF=="406408000.mbox-recv"{t=0; for(i=2;i<=11;i++) t+=$i; print t}' /proc/interrupts; }
python3 "$(dirname "$0")/a3i-recv.py" 14 > /tmp/a3i-damage.out & r=$!; sleep 0.5
id=$($Q org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript "$(dirname "$(realpath "$0")")/a3i-damage.js" a3idamage); $Q org.kde.KWin /Scripting/Script$id org.kde.kwin.Script.run; a=$(s); sleep 10; b=$(s); echo "irq/s $(( (b-a)/10 ))"; wait $r
sort -rn /tmp/a3i-damage.out | grep -v '^$' | head -${1:-25}
$Q org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript a3idamage >/dev/null
