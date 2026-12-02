#!/usr/bin/env node
/* 把 Live2D 模型（c_0120 鲸鱼娘）按表情烘焙成透明 PNG。
   用法：
     node render.js probe                 # 几档取景预览，用来看构图
     node render.js out <输出目录>         # 烘焙 8 个门面表情（睁眼 + 闭眼）
   取景参数：ZOOM / DX / DY 环境变量。
*/
const fs = require('fs');
const path = require('path');
// WSL 用 puppeteer（自带浏览器），Mac 用 puppeteer-core + 系统 Chrome（CHROME_PATH）
let puppeteer;
try { puppeteer = require('puppeteer'); } catch (e) { puppeteer = require('puppeteer-core'); }

const PORT = process.env.BAKE_PORT || 8099;
const BASE = `http://127.0.0.1:${PORT}`;
const W = 640, H = 800;

// 8 个门面对应的模型表情（manifest.json 里的名字）
const FACE_MAP = {
  neutral: '',            // 不套表情＝模型自身的平静待机脸
  happy: '开心兴奋',
  sad: '悲伤',
  angry: '生气',
  surprised: '感叹号',
  thinking: '问号',
  love: '爱心眼',
  sleepy: '闭眼口水'
};

// 取景：0.17 / dx -55 是实测「四边都不切」的一档（整只鲸鱼娘 + 尾巴 + 小桌子）。
// 之前 0.30 / dy 30 是胸像，头饰和两侧头发在出图时就被裁掉了，端上再怎么缩放都救不回来。
const FRAME = {
  zoom: parseFloat(process.env.ZOOM || '0.17'),
  dx: parseFloat(process.env.DX || '-55'),
  dy: parseFloat(process.env.DY || '0')
};

const LAUNCH = {
  headless: 'new',
  ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}),
  args: [
    '--no-sandbox', '--disable-setuid-sandbox',
    '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
    '--disable-dev-shm-usage'
  ]
};

(async () => {
  const mode = process.argv[2] || 'probe';
  const outDir = process.argv[3] || './out';

  const browser = await puppeteer.launch(LAUNCH);
  const page = await browser.newPage();
  await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });
  page.on('pageerror', e => console.log('  [pageerror]', e.message));
  await page.goto(`${BASE}/index.html`, { waitUntil: 'load' });

  const nExpr = await page.evaluate(() => window.loadExprs('model/exprs.json'));
  console.log('expressions loaded:', nExpr);
  const info = await page.evaluate(() => window.boot('model/bake.model3.json'));
  console.log('model canvas:', Math.round(info.w), 'x', Math.round(info.h),
              ' expressions:', info.expressions.length);

  // 截图整页（透明背景），而不是 extract(displayObject) —— 后者会按模型自身 4068px 边界出图
  const shot = async (name, opt) => {
    await page.evaluate(o => window.draw(o), opt);
    fs.mkdirSync(path.dirname(path.join(outDir, name)), { recursive: true });
    await page.screenshot({
      path: path.join(outDir, name), omitBackground: true,
      clip: { x: 0, y: 0, width: W, height: H }
    });
    return fs.statSync(path.join(outDir, name)).size;
  };

  if (mode === 'pat') {
    // 摸头动画：6 帧、10 fps；用的是模型自己的头/身体角度参数
    // 手写一版节奏：被摸到 → 歪下去 → 弹回来，避免 sin 对称出重复帧
    const TILT = [0, 7, 11, 8, 3, 0];
    const NOD  = [0, 3, 6, 4, 2, 0];
    const N = TILT.length;
    fs.mkdirSync(path.join(outDir, 'pat'), { recursive: true });
    for (let i = 0; i < N; i++) {
      await page.evaluate(() => window.boot('model/bake.model3.json'));
      await page.evaluate(o => window.drawPat(o), {
        ...FRAME,
        tilt: TILT[i],
        nod: NOD[i],
        eye: 1
      });
      const name = `pat/${String(i).padStart(2, '0')}.png`;
      await page.screenshot({
        path: path.join(outDir, name), omitBackground: true,
        clip: { x: 0, y: 0, width: W, height: H }
      });
      console.log(`  ${name} ${fs.statSync(path.join(outDir, name)).size} bytes`);
    }
    // 把 pat 段写进 pack.json（先跑 out 再跑 pat）
    const pj = path.join(outDir, 'pack.json');
    if (fs.existsSync(pj)) {
      const pack = JSON.parse(fs.readFileSync(pj, 'utf-8'));
      pack.pat = {
        fps: 10,
        frames: Array.from({ length: N }, (_, i) => `pat/${String(i).padStart(2, '0')}.png`)
      };
      fs.writeFileSync(pj, JSON.stringify(pack, null, 2) + '\n');
      console.log('  pack.json: pat 段已写入');
    }
  } else if (mode === 'probe') {
    for (const z of [0.18, 0.20, 0.32, 0.45, 0.62]) {
      const n = await shot(`probe-${z}.png`, { zoom: z, dx: 0, dy: 0 });
      console.log(`  probe-${z}.png  ${n} bytes`);
    }
  } else {
    // 表情是叠加量：每张图都重建模型，避免上一张的表情残留
    for (const [face, expr] of Object.entries(FACE_MAP)) {
      for (const closed of [false, true]) {
        await page.evaluate(() => window.boot('model/bake.model3.json'));
        const name = `faces/${face}${closed ? '.closed' : ''}.png`;
        const n = await shot(name, { ...FRAME, expr, closed });
        console.log(`  ${name.padEnd(24)} ${(expr || '(base)').padEnd(8)} ${n} bytes`);
      }
    }
    // 包描述：App 只认这个文件
    const pack = {
      id: 'deepseek_chan',
      ver: process.env.PACK_VER || '1.0.0',
      name: '鲸鱼娘 · DeepSeek娘',
      author: '上善无形 / ZipZipPipe / 氵六青',
      license: 'CC BY-NC-SA 4.0',
      source: 'https://github.com/Andersen216/dsh-whale-girl-live2d',
      note: '由 Live2D 模型 c_0120 烘焙的静态表情立绘（社区二创，非官方素材）',
      canvas: { w: W, h: H },
      anchor: 'bottom',
      default: 'neutral',
      faces: Object.fromEntries(Object.keys(FACE_MAP).map(f => [f, {
        open: `faces/${f}.png`, closed: `faces/${f}.closed.png`
      }]))
    };
    fs.writeFileSync(path.join(outDir, 'pack.json'),
                     JSON.stringify(pack, null, 2) + '\n');
    console.log('  pack.json written,', Object.keys(FACE_MAP).length, 'faces');
  }

  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
