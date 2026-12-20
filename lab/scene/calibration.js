// Calibration bars only. Deliberately fast frame-based motion even with no input.
const canvas = document.querySelector('canvas');
const {width, height} = canvas;
const test = canvas.dataset.test;
let offset = 0;
let pointer = 0;
let frame = 0;

function painter() {
    if (test === 'webgl') {
        const gl = canvas.getContext('webgl2');
        const ext = gl.getExtension('WEBGL_debug_renderer_info');
        console.info(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL));
        gl.enable(gl.SCISSOR_TEST);
        return (x, y, w, h, r, g, b) => {
            gl.scissor(x, height-y-h, w, h);
            gl.clearColor(r/255, g/255, b/255, 1);
            gl.clear(gl.COLOR_BUFFER_BIT);
        };
    }
    const ctx = canvas.getContext('2d');
    return (x, y, w, h, r, g, b) => {
        ctx.fillStyle = `rgb(${r} ${g} ${b})`;
        ctx.fillRect(x, y, w, h);
    };
}

const rect = painter();
function paint() {
    rect(0, 0, width, height, 26, 33, 65);
    frame += 3;
    for (let x = -70; x < width; x += 70) {
        rect(x + frame % 70, 35, 32, 245, 87, 177, 192);
    }
    rect(120 + offset, 120, 220, 160, 246, 178, 67);
    requestAnimationFrame(paint);
}
if (test !== 'animation') {
    canvas.onpointerdown = e => { pointer = e.clientX; };
    canvas.onpointermove = e => { if (e.buttons) offset = e.clientX - pointer; };
    window.onkeydown = e => { if (e.key === 'r') offset = 0; };
}
requestAnimationFrame(paint);
