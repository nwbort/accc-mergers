import { describe, expect, it } from 'vitest';
import * as icons from '..';

const modules = import.meta.glob(['../symbols/*.js', '../brands/*.js'], { eager: true });
const sources = import.meta.glob(['../symbols/*.js', '../brands/*.js'], {
  eager: true,
  query: '?raw',
  import: 'default',
});
const index = Object.values(
  import.meta.glob('../index.js', { eager: true, query: '?raw', import: 'default' }),
)[0];
const nameOf = (file) => file.match(/(\w+)\.js$/)[1];

describe('icons', () => {
  it('exports every icon file under its own name', () => {
    expect(Object.keys(icons).sort()).toEqual(Object.keys(modules).map(nameOf).sort());
    for (const [file, { default: Icon }] of Object.entries(modules)) {
      expect(icons[nameOf(file)]).toBe(Icon);
      expect(Icon.displayName).toBe(nameOf(file));
    }
  });

  // Either would put every page's icons back in the initial bundle.
  it('only re-exports from the index, and marks each icon pure', () => {
    const code = index.replace(/\/\*[\s\S]*?\*\//g, '').trim().split('\n').filter(Boolean);
    for (const line of code) expect(line).toMatch(/^export \{ default as \w+ \} from '.+';$/);
    for (const [file, source] of Object.entries(sources)) {
      expect(source, file).toContain('export default /*#__PURE__*/ create');
    }
  });
});
