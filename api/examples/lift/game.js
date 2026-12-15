function createGame() {
  let phase = 'ready', mode = 'waiting', score = 0;
  let tick = 0, chargeFrames = 0, glideFrames = 0;
  let y = 440, releaseY = 440, held = null, pointer = null;
  const x = 480;
  const gate = { left: 430, right: 530, top: 207, bottom: 255 };

  function event(e) {
    const id = e.pointerId ?? e.id ?? null;
    if (phase === 'ready') {
      if (e.type === 'keydown' && e.code === 'Space') held = 'space';
      else if (e.type === 'down') {
        held = 'pointer';
        pointer = id;
      } else return;
      phase = 'playing';
      mode = 'charging';
    } else if (mode === 'charging') {
      const released = held === 'space'
        ? e.type === 'keyup' && e.code === 'Space'
        : e.type === 'up' && pointer === id;
      if (!released) return;
      held = null;
      pointer = null;
      releaseY = y;
      mode = 'gliding';
    }
  }

  function step(dt) {
    tick++;
    if (mode === 'charging') {
      const n = ++chargeFrames;
      y = n <= 65 ? 440 - 2 * n : 210 + 6500 / n;
    } else if (mode === 'gliding') {
      const k = ++glideFrames;
      y = releaseY - k * (179 - k) / 90;
      if (k === 90) {
        const inside = x - 16 >= gate.left && x + 16 <= gate.right &&
          y - 16 >= gate.top && y + 16 <= gate.bottom;
        phase = inside ? 'won' : 'lost';
        score = inside ? 5 : 0;
        mode = 'stopped';
      }
    }
  }

  function state() {
    return { phase, score, mode, x, y, chargeFrames, glideFrames,
      boxWidth: 32, boxHeight: 32, gate: { ...gate } };
  }

  function grad(c, x1, y1, x2, y2, ...colors) {
    const g = c.createLinearGradient(x1, y1, x2, y2);
    colors.forEach((color, i) => g.addColorStop(i / (colors.length - 1), color));
    return g;
  }

  function path(c, color, trace) {
    c.beginPath();
    trace(c);
    c.fillStyle = color;
    c.fill();
  }

  function circle(c, x, y, r, color) {
    path(c, color, p => p.arc(x, y, r, 0, Math.PI * 2));
  }

  function label(c, value, x, y, size, color, align = 'left') {
    c.fillStyle = color;
    c.font = `bold ${size}px sans-serif`;
    c.textAlign = align;
    c.textBaseline = 'middle';
    c.fillText(value, x, y);
  }

  function round(c, x, y, w, h, r) {
    c.beginPath();
    c.moveTo(x + r, y);
    c.arcTo(x + w, y, x + w, y + h, r);
    c.arcTo(x + w, y + h, x, y + h, r);
    c.arcTo(x, y + h, x, y, r);
    c.arcTo(x, y, x + w, y, r);
    c.closePath();
  }

  function cloud(c, x, y, s, color) {
    c.save();
    c.translate(x, y);
    c.scale(s, s);
    path(c, color, p => {
      p.moveTo(-115, 5);
      p.bezierCurveTo(-97, -2, -79, -2, -64, -4);
      p.bezierCurveTo(-55, -17, -36, -20, -22, -15);
      p.bezierCurveTo(-5, -39, 26, -34, 37, -15);
      p.bezierCurveTo(53, -20, 68, -12, 74, -3);
      p.bezierCurveTo(92, -3, 109, 0, 118, 5);
      p.bezierCurveTo(76, 12, -65, 12, -115, 5);
    });
    c.restore();
  }

  function pine(c, x, y, h, color) {
    c.save();
    c.translate(x, y);
    c.scale(h / 60, h / 60);
    path(c, color, p => {
      p.moveTo(-2, 4); p.lineTo(-2, -10);
      p.quadraticCurveTo(-11, -8, -18, -12);
      p.quadraticCurveTo(-9, -17, -7, -23);
      p.lineTo(-14, -22); p.quadraticCurveTo(-6, -30, -4, -36);
      p.lineTo(-9, -34); p.quadraticCurveTo(-3, -45, 0, -60);
      p.quadraticCurveTo(4, -45, 10, -34); p.lineTo(5, -35);
      p.quadraticCurveTo(9, -27, 15, -23); p.lineTo(8, -23);
      p.quadraticCurveTo(11, -16, 18, -12);
      p.quadraticCurveTo(10, -9, 2, -11); p.lineTo(2, 4);
    });
    c.restore();
  }

  function landscape(c, t) {
    c.fillStyle = grad(c, 0, 0, 0, 540, '#181c47', '#373966', '#966b83', '#f4af88');
    c.fillRect(0, 0, 960, 540);
    const haze = c.createRadialGradient(252, 315, 25, 252, 315, 320);
    haze.addColorStop(0, '#ffd3a875');
    haze.addColorStop(1, '#ffd3a800');
    c.fillStyle = haze;
    c.fillRect(0, 0, 960, 540);
    for (let i = 0; i < 48; i++) {
      const sx = (i * 173 + 24) % 960, sy = 12 + (i * 71) % 218;
      c.globalAlpha = .23 + .14 * Math.cos(t * 1.1 + i * 1.8);
      circle(c, sx, sy, i % 7 === 0 ? 1.75 : .85, '#ffebcd');
    }
    c.globalAlpha = 1;
    circle(c, 252, 315, 61, grad(c, 0, 254, 0, 376, '#fff2c7', '#ffac83'));
    c.beginPath();
    c.arc(252, 315, 71, 0, Math.PI * 2);
    c.strokeStyle = '#ffe2b04d'; c.lineWidth = 1; c.stroke();

    const drift = Math.sin(t * .22) * 13;
    cloud(c, 132 + drift, 266, .83, '#f8dec552');
    cloud(c, 296 - drift, 324, 1.24, '#ffe8cda0');
    cloud(c, 89 + drift, 364, 1.07, '#ffedd58a');
    cloud(c, 812 - drift, 168, .83, '#e6d1d436');
    cloud(c, 726 + drift, 374, 1.46, '#ffdfc556');

    path(c, grad(c, 0, 348, 0, 540, '#8a6684', '#565474'), p => {
      p.moveTo(0, 404); p.bezierCurveTo(102, 396, 164, 350, 228, 356);
      p.bezierCurveTo(315, 366, 366, 422, 461, 414);
      p.bezierCurveTo(542, 407, 613, 371, 658, 365);
      p.bezierCurveTo(687, 360, 710, 374, 734, 366);
      p.bezierCurveTo(821, 335, 864, 293, 960, 334);
      p.lineTo(960, 540); p.lineTo(0, 540);
    });
    path(c, grad(c, 0, 374, 0, 540, '#635375', '#333758'), p => {
      p.moveTo(0, 383); p.bezierCurveTo(86, 361, 128, 388, 184, 407);
      p.bezierCurveTo(278, 440, 316, 437, 398, 425);
      p.bezierCurveTo(472, 414, 537, 460, 617, 439);
      p.bezierCurveTo(709, 415, 761, 378, 823, 399);
      p.bezierCurveTo(882, 417, 919, 399, 960, 387);
      p.lineTo(960, 540); p.lineTo(0, 540);
    });
    cloud(c, 661 + drift, 458, 1.35, '#edc4ba3d');
    cloud(c, 321 - drift, 466, 1.22, '#edc4ba40');
    for (let i = 0; i < 30; i++) {
      const px = 8 + i * 33, edge = Math.abs(px - 480) / 480;
      if (edge > .23) pine(c, px, 509 - 46 * edge + Math.sin(i * 1.7) * 6,
        19 + ((i * 17) % 30), '#35334f');
    }
    path(c, grad(c, 0, 450, 0, 540, '#252743', '#111830'), p => {
      p.moveTo(0, 454); p.bezierCurveTo(143, 464, 188, 484, 304, 514);
      p.bezierCurveTo(456, 544, 599, 525, 704, 496);
      p.bezierCurveTo(808, 467, 872, 470, 960, 442);
      p.lineTo(960, 540); p.lineTo(0, 540);
    });
    for (let i = 0; i < 16; i++) {
      const side = i < 8, j = i % 8;
      const px = side ? j * 28 + 7 : 959 - j * 29;
      pine(c, px, (side ? 470 : 456) + j * 5,
        (j < 3 ? 60 : 26) + ((i * 31) % 27), '#1c213b');
    }
  }

  function cloudGate(c, t) {
    const mint = '#b7ffe1';
    c.save();
    c.setLineDash([2, 7]);
    c.strokeStyle = '#f9e7d65c';
    c.beginPath(); c.moveTo(480, 258); c.lineTo(480, 431); c.stroke();
    c.setLineDash([]);
    cloud(c, 419, 256, .4, '#e6fff2ad');
    cloud(c, 542, 254, .43, '#e6fff2ac');
    c.fillStyle = grad(c, 0, 207, 0, 255, '#8df6d54e', '#9affdf13');
    c.fillRect(430, 207, 100, 48);
    c.lineWidth = 1;
    c.strokeStyle = '#adffe6a2';
    c.strokeRect(430, 207, 100, 48);
    c.strokeStyle = mint; c.lineWidth = 2.5; c.lineCap = 'round';
    c.beginPath();
    for (const s of [-1, 1]) {
      for (const v of [-1, 1]) {
        const a = 480 + s * 50, b = 231 + v * 24;
        c.moveTo(a - s * 13, b); c.lineTo(a, b); c.lineTo(a, b - v * 11);
      }
    }
    c.stroke();
    const glow = .65 + .25 * Math.sin(t * 2);
    c.globalAlpha = glow;
    for (const pos of [410, 550]) {
      path(c, mint, p => {
        p.moveTo(pos, 221); p.lineTo(pos + 4, 227);
        p.lineTo(pos, 233); p.lineTo(pos - 4, 227);
      });
    }
    c.globalAlpha = 1;
    label(c, '云门', 480, 180, 25, mint, 'center');
    c.restore();
  }

  function balloon(c, t) {
    const lift = mode === 'charging' ? 1 : mode === 'gliding' ? 1 - glideFrames / 90 : 0;
    if (lift > 0) {
      for (let i = 0; i < 6; i++) {
        const d = (i * 8 + tick * 1.4) % 48;
        c.globalAlpha = .48 * (1 - d / 48) * lift * Math.min(1, chargeFrames / 8);
        circle(c, x + Math.sin(i * 4 + t * 3) * (2 + .12 * d), y + 24 + d, 2.5 - d / 27, '#fff0be');
      }
      c.globalAlpha = 1;
    }
    c.save();
    c.translate(x, y);
    c.shadowBlur = 18; c.shadowColor = '#ffb97380';
    path(c, grad(c, -13, -17, 15, 16, '#ffe2a8', '#ffa46b', '#bf514e'), p => {
      p.moveTo(0, -16); p.bezierCurveTo(19, -16, 21, 2, 6, 14);
      p.quadraticCurveTo(0, 18, -6, 14);
      p.bezierCurveTo(-21, 2, -19, -16, 0, -16);
    });
    c.shadowBlur = 0;
    path(c, grad(c, -5, -16, 6, 15, '#fff0bd', '#ffc079', '#e17651'), p => {
      p.moveTo(0, -16); p.bezierCurveTo(9, -16, 11, 1, 3, 15);
      p.lineTo(-3, 15); p.bezierCurveTo(-11, 1, -9, -16, 0, -16);
    });
    path(c, '#fff2d4ba', p => {
      p.moveTo(-12, -4); p.quadraticCurveTo(-11, -11, -5, -13);
      p.quadraticCurveTo(-9, -9, -10, -4); p.quadraticCurveTo(-11, -2, -12, -4);
    });
    const sway = Math.sin(t * 5) * (1 + lift);
    c.beginPath(); c.moveTo(-5, 14); c.lineTo(-4 + sway, 23);
    c.moveTo(5, 14); c.lineTo(4 + sway, 23);
    c.strokeStyle = '#ffe3a9'; c.lineWidth = 1.3; c.stroke();
    path(c, '#a55747', p => {
      p.moveTo(-6 + sway, 22); p.lineTo(6 + sway, 22); p.lineTo(4 + sway, 29);
      p.quadraticCurveTo(sway, 31, -4 + sway, 29);
    });
    c.fillStyle = '#f7b87f'; c.fillRect(-6 + sway, 22, 12, 2);
    c.restore();
  }

  function hud(c) {
    c.fillStyle = '#f5c297'; c.fillRect(59, 39, 36, 3);
    label(c, '升空', 56, 78, 38, '#fff4db');
    label(c, '停在云门内', 58, 125, 25, '#ffe5c9');

    round(c, 798, 42, 112, 54, 18);
    c.fillStyle = '#181c42b0'; c.fill();
    c.strokeStyle = '#f6dfca44'; c.lineWidth = 1; c.stroke();
    label(c, `${score} 分`, 854, 71, 28, '#fff2d8', 'center');

    if (mode === 'stopped') {
      const win = phase === 'won';
      round(c, 608, 137, 302, 216, 22);
      c.fillStyle = grad(c, 608, 137, 910, 353, '#302d56f5', '#1b213ff5'); c.fill();
      c.strokeStyle = win ? '#b7ffe199' : '#ffcaab99'; c.stroke();
      c.fillStyle = win ? '#abfadd' : '#ffbd99'; c.fillRect(634, 163, 32, 3);
      label(c, win ? '稳入云门' : y < 223 ? '飞得太高' : '停得太低', 634, 196, 34, '#fff3dc');
      label(c, win ? '获得 5 分' : '本局 0 分', 635, 241, 24, win ? '#abfadd' : '#ffbd99');
      round(c, 634, 277, 250, 50, 13);
      c.fillStyle = win ? '#b7ffe1' : '#ffdbb9'; c.fill();
      label(c, '点击重玩', 759, 303, 24, '#222647', 'center');
    } else {
      const status = mode === 'charging' ? '松开后开始滑行' : mode === 'gliding' ? '滑行中，等气球停稳' : '长按空格或屏幕';
      label(c, status, 910, 133, 24, '#fff1dc', 'right');
      if (mode === 'waiting') label(c, '松开后滑行', 910, 170, 24, '#ffe0c5', 'right');
      if (mode === 'gliding') {
        round(c, 748, 160, 162, 5, 2.5);
        c.fillStyle = '#fff1dc35'; c.fill();
        const w = 162 * (1 - glideFrames / 90);
        if (w > 0) {
          round(c, 910 - w, 160, w, 5, Math.min(w / 2, 2.5));
          c.fillStyle = '#b7ffe1'; c.fill();
        }
      }
    }
  }

  function draw(c) {
    const t = tick / 60;
    landscape(c, t);
    cloudGate(c, t);
    balloon(c, t);
    hud(c);
  }

  return { step, draw, event, state };
}