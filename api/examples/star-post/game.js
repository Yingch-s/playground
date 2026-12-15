function createGame(sprite) {
  const order = [2, 1, 3];
  const cards = [200, 480, 760].map((x, i) => ({
    x, id: i + 1, selected: false, wrong: false, stampAge: 12, stampOK: false
  }));
  const navy = '#20314b', gold = '#9c621a', red = '#a63645';
  let phase = 'ready', score = 0, time = 0;

  function step(dt) {
    time += dt;
    for (const card of cards) if (card.stampAge < 12) card.stampAge++;
  }

  function event(e) {
    if (phase === 'won' || phase === 'lost') return;
    if (e.type !== 'down') return;
    phase = 'playing';
    const card = cards.find(a => Math.abs(e.x - a.x) <= 110 && Math.abs(e.y - 280) <= 80);
    if (!card) return;
    const ok = card.id === order[score];
    card.stampAge = 0;
    card.stampOK = ok;
    if (ok) {
      card.selected = true;
      if (++score === 3) phase = 'won';
    } else {
      card.wrong = true;
      phase = 'lost';
    }
  }

  function state() {
    return {
      phase, score, order: order.slice(),
      next: phase === 'won' || phase === 'lost' ? null : order[score],
      cards: cards.map(({ id, x, selected, wrong, stampAge }) => ({
        id, x, y: 280, selected, wrong, stampAlpha: 1 - stampAge / 12
      }))
    };
  }

  function box(c, x, y, w, h, r, fill, stroke, weight = 1) {
    c.beginPath();
    c.roundRect(x, y, w, h, r);
    if (fill) { c.fillStyle = fill; c.fill(); }
    if (stroke) { c.strokeStyle = stroke; c.lineWidth = weight; c.stroke(); }
  }

  function text(c, value, x, y, size, color = navy, align = 'left', weight = 800) {
    c.fillStyle = color;
    c.font = `${weight} ${size}px "PingFang SC","Microsoft YaHei",sans-serif`;
    c.textAlign = align;
    c.textBaseline = 'middle';
    c.fillText(value, x, y);
  }

  function line(c, points, color, width) {
    c.beginPath();
    c.moveTo(points[0], points[1]);
    for (let i = 2; i < points.length; i += 2) c.lineTo(points[i], points[i + 1]);
    c.strokeStyle = color;
    c.lineWidth = width;
    c.lineCap = 'round';
    c.lineJoin = 'round';
    c.stroke();
  }

  function star(c, x, y, r, fill, stroke, tips = 4, angle = 0) {
    c.beginPath();
    for (let i = 0; i < tips * 2; i++) {
      const a = angle - Math.PI / 2 + Math.PI * i / tips;
      const k = i % 2 ? r * .43 : r;
      if (!i) c.moveTo(x + Math.cos(a) * k, y + Math.sin(a) * k);
      else c.lineTo(x + Math.cos(a) * k, y + Math.sin(a) * k);
    }
    c.closePath();
    c.fillStyle = fill;
    c.fill();
    if (stroke) { c.strokeStyle = stroke; c.lineWidth = 3; c.lineJoin = 'round'; c.stroke(); }
  }

  function mark(c, x, y, ok, size, ink) {
    c.save();
    c.translate(x, y);
    c.scale(size, size);
    if (ok) line(c, [-8, 0, -2, 6, 9, -7], ink, 3.5);
    else {
      line(c, [-6, -6, 6, 6], ink, 3.5);
      line(c, [6, -6, -6, 6], ink, 3.5);
    }
    c.restore();
  }

  function desktop(c) {
    const g = c.createLinearGradient(0, 0, 940, 540);
    g.addColorStop(0, '#ffe6ab');
    g.addColorStop(.51, '#edb975');
    g.addColorStop(1, '#d49254');
    c.fillStyle = g;
    c.fillRect(0, 0, 960, 540);
    for (let i = 0; i < 66; i++) {
      const y = 3 + i * 8.4, n = Math.sin(i * 4.7), k = Math.cos(i * 1.3);
      c.beginPath();
      c.moveTo(-30, y);
      c.bezierCurveTo(160, y + 24 * n, 237, y - 20 * k, 437, y + 5 * n);
      c.bezierCurveTo(648, y + 21 * k, 726, y - 26 * n, 990, y + 6 * k);
      c.strokeStyle = i % 4 ? 'rgba(126,64,27,.105)' : 'rgba(255,247,202,.38)';
      c.lineWidth = i % 7 === 0 ? 2 : 1;
      c.stroke();
    }
    for (const y of [119, 383, 514]) {
      line(c, [-10, y, 970, y], '#9b562e37', 2);
      line(c, [-10, y + 2, 970, y + 2], '#fff1b571', 1);
    }
    const light = c.createRadialGradient(181, 34, 18, 181, 34, 677);
    light.addColorStop(0, '#fff9d7a6');
    light.addColorStop(1, '#fff1c000');
    c.fillStyle = light;
    c.fillRect(0, 0, 960, 540);

    c.save();
    c.translate(64, 436);
    c.rotate(-.23);
    c.shadowColor = '#703e3461';
    c.shadowOffsetY = 5;
    c.shadowBlur = 9;
    star(c, 0, 0, 29, '#ffcb65', '#fff2cf', 5);
    c.shadowColor = 'transparent';
    star(c, -2, -4, 13, '#ffe8a1', null, 5);
    c.restore();

    c.save();
    c.translate(889, 446);
    c.rotate(.19);
    c.shadowColor = '#703e3461';
    c.shadowOffsetY = 5;
    c.shadowBlur = 9;
    box(c, -33, -40, 66, 80, 7, '#ffefd5');
    c.shadowColor = 'transparent';
    for (let y = -32; y < 39; y += 8) for (const x of [-32, 32]) {
      c.beginPath(); c.arc(x, y, 2, 0, 7); c.fillStyle = '#d79959'; c.fill();
    }
    box(c, -25, -32, 50, 64, 3, '#d97066', '#b55250');
    c.beginPath();
    c.moveTo(11, -19);
    c.bezierCurveTo(-14, -26, -26, 0, -10, 14);
    c.bezierCurveTo(-1, 22, 12, 20, 17, 9);
    c.bezierCurveTo(-4, 14, -11, -10, 11, -19);
    c.fillStyle = '#fff1ce';
    c.fill();
    star(c, 11, -5, 7, '#ffdf96');
    line(c, [-15, 25, 15, 25], '#ffe3c3', 1.5);
    c.restore();

    for (let i = 0; i < 6; i++) {
      const xs = [39, 120, 837, 932, 902, 54];
      const ys = [168, 472, 154, 356, 161, 325];
      const pulse = Math.sin(time * 2 + i * 1.5);
      star(c, xs[i], ys[i], 5 + (i % 3) * 2 + pulse, i % 2 ? '#fff2c1' : '#ffe09a');
    }
  }

  function header(c) {
    box(c, 48, 29, 864, 92, 22, '#b36e432e');
    box(c, 44, 23, 872, 92, 22, '#fff4d9', '#fffbe9', 2);
    box(c, 53, 32, 854, 74, 15, null, '#e6c697');
    c.beginPath();
    c.arc(96, 69, 26, 0, 7);
    c.fillStyle = navy;
    c.fill();
    c.beginPath();
    c.ellipse(96, 69, 20, 6.5, -.53, 0, 7);
    c.strokeStyle = '#ffdf91'; c.lineWidth = 1.3; c.stroke();
    star(c, 96, 69, 13, '#ffd67b');
    text(c, '星空邮局', 136, 71, 38);
    line(c, [318, 44, 318, 94], '#e5c593', 1.5);
    text(c, '邮戳顺序', 346, 70, 24);
    for (let i = 0; i < 3; i++) {
      const x = 470 + 62 * i;
      box(c, x - 19, 49, 38, 40, 10, i === score && phase !== 'lost' ? '#ffdc8c' : '#f4e5c6');
      text(c, order[i], x, 70, 26, i < score ? '#886441' : navy, 'center');
      if (i < 2) {
        line(c, [x + 24, 69, x + 37, 69], '#946e48', 1.8);
        line(c, [x + 33, 65, x + 37, 69, x + 33, 73], '#946e48', 1.8);
      }
    }
    line(c, [627, 44, 627, 94], '#e5c593', 1.5);
    text(c, `得分 ${score}`, 648, 70, 24);
    text(c, `下一张 ${phase === 'won' || phase === 'lost' ? '—' : order[score]}`, 884, 70, 24, navy, 'right');

    line(c, [228, 159, 367, 159], '#a76b3e85', 1);
    line(c, [593, 159, 732, 159], '#a76b3e85', 1);
    star(c, 228, 159, 4, '#875134');
    star(c, 732, 159, 4, '#875134');
    box(c, 376, 140, 208, 38, 19, '#fff0cb', '#ffefcc');
    text(c, '今夜的明信片', 480, 160, 24, '#69452e', 'center');
  }

  function postcard(c, a) {
    const x = a.x - 110;
    const edge = a.wrong ? '#bd4b52' : a.selected ? '#cc8b27' : '#bd865c';
    const paper = c.createLinearGradient(x, 200, x + 202, 360);
    paper.addColorStop(0, '#fff8e5');
    paper.addColorStop(1, '#f9e5bd');
    c.save();
    c.shadowColor = '#743b2f76';
    c.shadowBlur = 14;
    c.shadowOffsetY = 8;
    box(c, x, 200, 220, 160, 13, paper);
    c.restore();
    box(c, x + 1, 201, 218, 158, 12, null, edge, a.selected || a.wrong ? 3.5 : 1.3);
    box(c, x + 7, 207, 206, 146, 8, null, a.selected ? '#e5ae4c' : '#debf91');
    box(c, x + 27, 216, 166, 128, 7, '#fffbef', '#d9b888');
    const iw = sprite.naturalWidth || sprite.width;
    const ih = sprite.naturalHeight || sprite.height;
    const scale = Math.min(156 / iw, 118 / ih);
    const w = iw * scale, h = ih * scale;
    c.drawImage(sprite, a.x - w / 2, 280 - h / 2, w, h);
    box(c, x + 4, 217, 24, 40, 5, '#f3dbac', '#fffae9');
    text(c, a.id, x + 16, 238, 24, navy, 'center');
    for (const dx of [15, 205]) {
      star(c, x + dx, 334, 5, '#c09154');
    }
    if (a.stampAge < 12) {
      const ink = a.stampOK ? '#955415' : '#a51d36';
      c.save();
      c.globalAlpha = 1 - a.stampAge / 12;
      c.translate(a.x, 280);
      c.rotate(-.16);
      c.beginPath();
      c.arc(0, 0, 26, 0, 7);
      c.fillStyle = '#fff4db';
      c.fill();
      c.strokeStyle = ink; c.lineWidth = 2.6; c.stroke();
      c.beginPath();
      c.setLineDash([2, 3]);
      c.arc(0, 0, 21, 0, 7);
      c.lineWidth = 1.2; c.stroke();
      c.setLineDash([]);
      mark(c, 0, 0, a.stampOK, 1.25, ink);
      c.restore();
    }
    if (a.selected) {
      box(c, x + 172, 320, 36, 29, 9, '#ffe6a3', '#ae741d', 1.5);
      mark(c, x + 190, 334, true, .83, gold);
    }
    if (a.wrong) {
      box(c, x + 172, 211, 36, 29, 9, '#ffe5dc', '#ba5360', 1.5);
      mark(c, x + 190, 225, false, .9, red);
    }
  }

  function footer(c) {
    const end = phase === 'won' || phase === 'lost';
    const ok = phase === 'won';
    c.save();
    c.shadowColor = '#783d2c50';
    c.shadowOffsetY = 6;
    c.shadowBlur = 11;
    box(c, 150, 398, 660, 95, 18, end ? (ok ? '#273e53' : '#673b47') : '#fff1d2');
    c.restore();
    box(c, 157, 405, 646, 81, 13, null, end ? '#ffdfa965' : '#debd8c');
    const tint = end ? '#ffdf9c' : '#825332';
    box(c, 177, 423, 63, 45, 6, end ? '#fff0c5' : '#ffdb8e', tint, 1.5);
    if (end) mark(c, 208.5, 445, ok, 1.5, ok ? gold : red);
    else {
      line(c, [179, 427, 209, 448, 238, 427], tint, 1.7);
      line(c, [180, 465, 198, 447], tint, 1.4);
      line(c, [237, 465, 220, 447], tint, 1.4);
      star(c, 209, 448, 6, '#a46240', null, 5);
    }
    text(c, end ? (ok ? '寄送成功' : '投递失败') : (phase === 'ready' ? '待寄' : '寄送中'),
      257, 447, 30, end ? '#fff3d5' : navy);
    if (end) {
      box(c, 589, 422, 191, 47, 23, '#ffe0a0');
      text(c, '点击重玩', 684.5, 447, 25, navy, 'center');
    } else {
      text(c, '按邮戳顺序点击明信片', 780, 447, 24, '#69452e', 'right', 700);
    }
  }

  function draw(c) {
    desktop(c);
    header(c);
    for (const card of cards) postcard(c, card);
    footer(c);
  }

  return { step, draw, event, state };
}