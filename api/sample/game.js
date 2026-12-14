"use strict";

const notify = (type, extra = {}) => parent.postMessage({channel: "playground-v1", type, ...extra}, "*");
window.addEventListener("error", () => notify("error"));
window.addEventListener("unhandledrejection", () => notify("error"));

const W = 960, H = 540, X = 165;
const clamp = y => Phaser.Math.Clamp(y, 83, H - 52);
const font = '"Segoe UI", "Microsoft YaHei", sans-serif';
const lanes = [112, 188, 266, 344, 427];

class SkyMail extends Phaser.Scene {
  preload() {
    this.failed = false;
    this.load.on("loaderror", file => {
      this.failed = true;
      notify("error", {file: file.key});
    });
    for (const name of ["pilot", "storm", "mail", "island"])
      this.load.image(name, "assets/" + name + ".svg");
  }

  label(x, y, text, size, color = "#fff") {
    return this.add.text(x, y, text, {fontFamily:font, fontSize:size, fontStyle:"bold", color,
      padding:{x:2, y:6}}).setOrigin(.5);
  }

  skies() {
    const texture = this.textures.createCanvas("sky", W, H);
    const c = texture.context;
    const sky = c.createLinearGradient(0,0,0,H);
    sky.addColorStop(0, "#1485db"); sky.addColorStop(.56, "#71dbfa"); sky.addColorStop(1, "#ffe9bd");
    c.fillStyle = sky; c.fillRect(0,0,W,H);
    const light = c.createRadialGradient(742,97,28,742,97,250);
    light.addColorStop(0, "#fffedbd9"); light.addColorStop(1, "#ffecca00");
    c.fillStyle = light; c.fillRect(0,0,W,H);
    c.fillStyle = "#fffddd"; c.beginPath(); c.arc(742,97,43,0,Math.PI*2); c.fill();
    texture.refresh();
    this.add.image(0,0,"sky").setOrigin(0);
    const brush = this.make.graphics({add:false});
    for (const [dy,color] of [[9,0xaddff5],[3,0xfff6e7],[0,0xffffff]]) {
      brush.fillStyle(color);
      for (const [x,y,r] of [[27,62,19],[57,46,32],[88,57,22],[111,65,14]])
        brush.fillCircle(x,y+dy,r);
      brush.fillRoundedRect(12,58+dy,110,22,12);
    }
    brush.generateTexture("cloud",136,96);
    brush.destroy();
    this.layers = [];
    const drift = (key,x,y,scale,speed,alpha) => {
      const sprite = this.add.image(x,y,key).setScale(scale).setAlpha(alpha);
      this.layers.push({sprite, speed, y});
    };
    for (let i=0;i<9;i++) drift("cloud", 135*i, 50+(i*149)%368, .8+i%4*.42, 9+i, .35);
    drift("island", 666, 244, .38, 19, .46);
    drift("island", 305, 402, .67, 32, .83);
    drift("island", 925, 148, .46, 27, .75);
    for (let i=0;i<9;i++) drift("cloud", i*157-100, 508+(i%3)*37, 2+i%4*.2, 44+i*2, .88);
    this.trail = this.add.graphics();
  }

  create() {
    if (this.failed) return;
    this.skies();
    this.phase = "ready";
    this.target = 266;
    this.elapsed = this.cooldown = this.score = this.invincible = 0;
    this.lives = 3;
    this.items = [];
    this.pilot = this.add.image(X,266,"pilot").setDisplaySize(124,75);
    this.spawn("mail", 408, 266);
    this.spawn("storm", 584, 125);
    this.spawn("mail", 780, 345);

    const hud = this.add.graphics().fillStyle(0x06204a,.78);
    hud.fillRoundedRect(20,18,144,48,24).fillRoundedRect(801,18,139,48,24);
    this.add.image(53,42,"mail").setDisplaySize(36,29);
    this.counter = this.label(112,42,"0 / 10",23);
    this.hearts = this.label(871,42,"♥ ♥ ♥",28,"#ff9086");
    const pill = this.add.graphics().fillStyle(0x07234d,.89).fillRoundedRect(0,0,450,54,27);
    this.hint = this.add.container(255,438,[pill,this.label(225,26,"按 ↑ ↓ 或拖动飞机起飞，收集 10 封信",21)]);
    this.keys = this.input.keyboard.createCursorKeys();
    this.input.keyboard.on("keydown-SPACE", event => { if (!event.repeat) this.action(); });
    this.input.keyboard.on("keydown-P", event => { if (!event.repeat) this.action(); });
    this.pauseButton = document.getElementById("pause");
    this.pauseButton.onclick = () => {
      this.pauseButton.blur();
      this.action();
    };
    const canvas = this.game.canvas;
    const move = event => {
      const rect = canvas.getBoundingClientRect();
      this.target = clamp((event.clientY-rect.top)*H/rect.height);
    };
    canvas.addEventListener("pointerdown", event => {
      if (!event.isPrimary || this.phase === "end") return;
      canvas.setPointerCapture(event.pointerId);
      if (this.phase !== "fly") this.action();
      move(event);
    });
    canvas.addEventListener("pointermove", event => {
      if (event.isPrimary && event.buttons && this.phase === "fly") move(event);
    });
    this.game.events.on(Phaser.Core.Events.BLUR, () => {
      if (this.phase === "fly") this.action();
    });
    notify("ready");
  }

  action() {
    if (this.phase === "end") return;
    this.pauseButton.hidden = false;
    if (this.phase === "fly") {
      this.phase = "pause";
      this.pauseButton.textContent = "▶";
      this.pauseButton.setAttribute("aria-label","继续");
      this.hint.list[1].setText("已暂停，点击画面或按空格继续");
      this.hint.setVisible(true);
    } else {
      this.phase = "fly";
      this.pauseButton.textContent = "Ⅱ";
      this.pauseButton.setAttribute("aria-label","暂停");
      this.hint.setVisible(false);
    }
  }

  spawn(kind,x,y) {
    const mail = kind === "mail";
    const sprite = this.add.image(x,y,kind).setDisplaySize(mail?55:86,mail?44:70);
    this.items.push({sprite, y, mail});
  }

  finish() {
    this.phase = "end";
    this.pauseButton.hidden = true;
    const win = this.score === 10;
    this.add.rectangle(480,270,W,H,0x041530,.56);
    this.add.graphics().fillStyle(0x081d40,.95).fillRoundedRect(275,151,410,238,30);
    this.label(480,214,win?"全部送达！":"返回邮局",38,win?"#70fce1":"#ffffff");
    this.label(480,270,"本轮收集了 " + this.score + " 封信",23,"#bce9ff");
    this.add.graphics().fillStyle(0x54eece).fillRoundedRect(396,310,168,52,26);
    this.label(480,336,"再飞一次",22,"#08244b").setInteractive({useHandCursor:true})
      .setSize(168,52).on("pointerup", () => location.reload());
    notify("complete",{score:this.score});
  }

  collect(item) {
    if (item.mail) {
      this.score++;
      this.counter.setText(this.score+" / 10");
      for (let i=0;i<8;i++) {
        const particle = this.add.star(item.sprite.x,item.sprite.y,4,2,8,0xffeb78);
        this.tweens.add({targets:particle,x:particle.x+65*Math.cos(i*.785),
          y:particle.y+65*Math.sin(i*.785),alpha:0,duration:460,onComplete:()=>particle.destroy()});
      }
    } else if (this.invincible <= 0) {
      this.hearts.setText(Array(--this.lives).fill("♥").join(" "));
      this.invincible = 1.4;
      this.cameras.main.shake(160,.008);
    }
  }

  update(time, ms) {
    if (this.failed || this.phase === "end" || this.phase === "pause") return;
    const dt = Math.min(ms,50) / 1000;
    const direction = Number(this.keys.down.isDown)-Number(this.keys.up.isDown);
    if (direction && this.phase === "ready") this.action();
    const flying = this.phase === "fly";
    for (const {sprite,speed,y} of this.layers) {
      sprite.x -= speed * dt * (flying ? 1 : .24);
      if (sprite.x < -sprite.displayWidth/2) sprite.x = W+sprite.displayWidth/2;
      sprite.y = y + Math.sin(time*.001+speed)*4;
    }
    if (direction) this.target = clamp(this.pilot.y+direction*370*dt);
    const dy = Phaser.Math.Clamp(this.target-this.pilot.y,-420*dt,420*dt);
    this.pilot.y += dy;
    this.pilot.angle = Phaser.Math.Linear(this.pilot.angle,dy*2+Math.sin(time*.004)*2,.19);
    this.pilot.setAlpha(this.invincible>0 && Math.sin(time*.035)>0 ? .42 : 1);
    this.trail.clear();
    for(let i=0;i<13;i++)
      this.trail.fillStyle(0xffffff,.67-i*.05).fillCircle(119-i*11-(time*.08)%11,
        this.pilot.y+7+Math.sin(time*.004+i*.38)*4,i*.62+2);
    if (!flying) return;
    this.elapsed += dt;
    this.invincible -= dt;
    this.cooldown -= dt;
    if (this.cooldown <= 0) {
      const row = Phaser.Math.Between(0,4);
      this.spawn("mail",1040,lanes[row]);
      this.spawn("storm",1112,lanes[(row+Phaser.Math.Between(2,3))%5]);
      this.cooldown = Math.max(1.12,1.53-this.score*.045);
    }
    this.items = this.items.filter(item => {
      const s = item.sprite;
      s.x -= dt * (195+Math.min(100,this.elapsed*3.4));
      s.y = item.y + Math.sin(time*.004+s.x*.012)*8;
      s.angle = item.mail ? Math.sin(time*.003+s.x*.015)*12 : 0;
      const hit = Math.hypot((s.x-X)/66, (s.y-this.pilot.y)/(item.mail?47:44)) < 1;
      if (hit) this.collect(item);
      if (hit || s.x < -65) { s.destroy(); return false; }
      return true;
    });
    if (this.score >= 10 || !this.lives) this.finish();
  }
}

new Phaser.Game({type:Phaser.CANVAS, width:W, height:H, parent:"game", banner:false,
  audio:{noAudio:true}, loader:{imageLoadType:"HTMLImageElement",crossOrigin:"anonymous"},
  scene:SkyMail});
