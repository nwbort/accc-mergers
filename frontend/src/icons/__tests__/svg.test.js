// @vitest-environment node
import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const path = (relative) => fileURLToPath(new URL(relative, import.meta.url));
const SVG_DIR = path('../svg/');
const SYMBOLS_DIR = path('../symbols/');
const PACKAGE_DIR = path('../../../node_modules/@material-symbols/svg-400/rounded/');

const used = [
  ...new Set(
    fs
      .readdirSync(SYMBOLS_DIR)
      .filter((file) => file.endsWith('.js'))
      .map((file) => {
        const source = fs.readFileSync(SYMBOLS_DIR + file, 'utf8');
        const svg = source.match(/from '\.\.\/svg\/([\w-]+\.svg)\?raw'/);
        if (!svg) throw new Error(`symbols/${file} doesn't import an SVG from ../svg/`);
        return svg[1];
      }),
  ),
].sort();
const committed = () => fs.readdirSync(SVG_DIR).filter((file) => file.endsWith('.svg')).sort();

// `npm run icons` sets this to copy in the SVGs that symbols/ imports.
if (process.env.UPDATE_ICONS) {
  fs.mkdirSync(SVG_DIR, { recursive: true });
  for (const file of committed()) if (!used.includes(file)) fs.rmSync(SVG_DIR + file);
  for (const file of used) fs.copyFileSync(PACKAGE_DIR + file, SVG_DIR + file);
}

describe('icons/svg (run `npm run icons`)', () => {
  it('holds exactly the SVGs the icons import', () => {
    expect(committed()).toEqual(used);
  });

  it.each(used)('%s matches @material-symbols/svg-400', (file) => {
    expect(fs.readFileSync(SVG_DIR + file, 'utf8')).toBe(
      fs.readFileSync(PACKAGE_DIR + file, 'utf8'),
    );
  });
});
