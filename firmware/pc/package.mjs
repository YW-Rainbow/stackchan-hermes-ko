#!/usr/bin/env node
// Linux 빌드 PC에서 Windows 설치 폴더를 준비한다.
//   node firmware/pc/package.mjs --build <StackChan/firmware/build> --out <설치 폴더> --name <버전 이름> [--allow-sample]
// 빌드 폴더의 stack-chan.bin, ota_data_initial.bin, partition_table/partition-table.bin을 검사해
// <설치 폴더>/firmware/<버전 이름>/ 에 app.bin, otadata.bin, partition-table.bin, manifest.json, SHA256SUMS.txt를 만든다.
// 같은 이름의 버전이 있으면 멈추고, 기존 latest는 previous가 된다. 설치 폴더의 백업, 기록, esptool은 건드리지 않는다.
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const APP_AT = 0x20000, APP_MAX = 0x4f0000, OTADATA_AT = 0xd000, OTADATA_SIZE = 8192;
const TOOL_FILES = ['백업하기.bat', '올리기.bat', '되돌리기.bat', '기록받기.bat', 'README.md',
  'scripts/stackchan.ps1', 'scripts/stackchan-lib.ps1'];

function fail(msg) {
  console.error(`멈춤: ${msg}`);
  process.exit(1);
}

function parseArgs(argv) {
  const o = { allowSample: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--allow-sample') o.allowSample = true;
    else if (['--build', '--out', '--name'].includes(a) && i + 1 < argv.length) o[a.slice(2)] = argv[++i];
    else fail(`알 수 없는 인자: ${a}`);
  }
  if (!o.build || !o.out || !o.name) fail('사용법: node package.mjs --build <빌드 폴더> --out <설치 폴더> --name <버전 이름> [--allow-sample]');
  return o;
}

function readTable(buf) {
  const rows = [];
  for (let i = 0; i + 32 <= buf.length; i += 32) {
    if (buf[i] === 0xaa && buf[i + 1] === 0x50) {
      rows.push({ type: buf[i + 2], subtype: buf[i + 3], offset: buf.readUInt32LE(i + 4), size: buf.readUInt32LE(i + 8) });
      continue;
    }
    if (buf[i] === 0xeb && buf[i + 1] === 0xeb) {
      const md5 = createHash('md5').update(buf.subarray(0, i)).digest();
      if (!md5.equals(buf.subarray(i + 16, i + 32))) fail('파티션 표의 MD5가 맞지 않습니다.');
      break;
    }
    if (buf[i] === 0xff && buf[i + 1] === 0xff) break;
    fail('파티션 표를 읽지 못했습니다.');
  }
  return rows;
}

const sha256 = (buf) => createHash('sha256').update(buf).digest('hex');

function writeAtomic(file, text) {
  fs.writeFileSync(`${file}.tmp`, text);
  fs.renameSync(`${file}.tmp`, file);
}

const opt = parseArgs(process.argv.slice(2));
if (!NAME.test(opt.name) || opt.name.includes('..')) fail('버전 이름은 영문, 숫자, 점, 밑줄, 하이픈만 씁니다.');

const read = (...p) => {
  const f = path.join(opt.build, ...p);
  if (!fs.existsSync(f)) fail(`빌드 결과가 없습니다: ${f}`);
  return fs.readFileSync(f);
};
const app = read('stack-chan.bin');
const otadata = read('ota_data_initial.bin');
const table = read('partition_table', 'partition-table.bin');

if (app.length === 0 || app.length > APP_MAX) fail(`stack-chan.bin 크기(${app.length})가 앱 영역 0x4f0000을 넘습니다.`);
if (app[0] !== 0xe9) fail('stack-chan.bin이 ESP 앱 이미지가 아닙니다.');
if (otadata.length !== OTADATA_SIZE) fail(`ota_data_initial.bin 크기가 ${OTADATA_SIZE}바이트가 아닙니다.`);
const rows = readTable(table);
const otaRow = rows.filter((r) => r.type === 1 && r.subtype === 0 && r.offset === OTADATA_AT && r.size === OTADATA_SIZE);
const appRow = rows.filter((r) => r.type === 0 && r.offset === APP_AT && r.size >= app.length);
if (otaRow.length !== 1 || appRow.length !== 1) fail('파티션 표가 공식 배치(otadata 0xd000, 앱 0x20000)와 다릅니다.');
const sample = app.includes('example.invalid');
if (sample && !opt.allowSample) fail('example.invalid 샘플 빌드입니다. 실제 서버 주소로 다시 빌드해 주세요. 빌드 확인용으로 묶으려면 --allow-sample을 붙입니다.');

const fwDir = path.join(opt.out, 'firmware');
const target = path.join(fwDir, opt.name);
if (fs.existsSync(target)) fail(`이미 있는 버전입니다: ${opt.name}. 기존 버전은 지우거나 덮어쓰지 않습니다.`);
fs.mkdirSync(fwDir, { recursive: true });
const latestFile = path.join(fwDir, 'latest.txt');
let oldLatest = '';
if (fs.existsSync(latestFile)) {
  oldLatest = fs.readFileSync(latestFile, 'utf8').trim();
  if (!NAME.test(oldLatest) || !fs.existsSync(path.join(fwDir, oldLatest))) fail('기존 latest.txt가 올바르지 않습니다. 직접 확인해 주세요.');
}

const files = { 'app.bin': app, 'otadata.bin': otadata, 'partition-table.bin': table };
files['manifest.json'] = Buffer.from(JSON.stringify({
  format: 1, name: opt.name, chip: 'esp32s3', flashSize: '16MB', sample,
  files: {
    'app.bin': { offset: '0x20000', size: app.length },
    'otadata.bin': { offset: '0xd000', size: otadata.length },
    'partition-table.bin': { offset: '0x8000', size: table.length },
  },
}, null, 2) + '\n');
const tmp = path.join(fwDir, `.${opt.name}.partial-${process.pid}`);
fs.mkdirSync(tmp);
for (const [f, buf] of Object.entries(files)) fs.writeFileSync(path.join(tmp, f), buf);
fs.writeFileSync(path.join(tmp, 'SHA256SUMS.txt'), Object.entries(files).map(([f, buf]) => `${sha256(buf)}  ${f}\n`).join(''));
fs.renameSync(tmp, target);

fs.mkdirSync(path.join(opt.out, 'scripts'), { recursive: true });
for (const f of TOOL_FILES) fs.copyFileSync(path.join(HERE, f), path.join(opt.out, f));
if (oldLatest && oldLatest !== opt.name) writeAtomic(path.join(fwDir, 'previous.txt'), `${oldLatest}\n`);
writeAtomic(latestFile, `${opt.name}\n`);

console.log(`준비했습니다: firmware/${opt.name} (app ${app.length}바이트${sample ? ', 샘플' : ''})`);
console.log(`latest=${opt.name}${oldLatest && oldLatest !== opt.name ? ` previous=${oldLatest}` : ''}`);
