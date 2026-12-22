import { afterEach, describe, expect, it } from 'vitest';
import { renderPage, setStandardSite, standardSiteLinks } from '../../../prerender.js';

const PUB = 'at://did:plc:x/site.standard.publication/abc';
const DOC = 'at://did:plc:x/site.standard.document/def';
const STATE = { publication: { uri: PUB }, documents: { '/quarterly/26Q3': { uri: DOC } } };

afterEach(() => setStandardSite(null));

describe('Standard.site verification links', () => {
  it('writes nothing until something is published', () => {
    for (const state of [null, {}, { publication: null, documents: {} }]) {
      setStandardSite(state);
      expect(standardSiteLinks('/')).toBe('');
      expect(standardSiteLinks('/quarterly/26Q3')).toBe('');
    }
  });

  it('links a document from its own address only', () => {
    setStandardSite(STATE);
    expect(standardSiteLinks('/quarterly/26Q3')).toContain(`rel="site.standard.document" href="${DOC}"`);
    expect(standardSiteLinks('/quarterly/26Q3')).toContain(`rel="site.standard.publication" href="${PUB}"`);
    expect(standardSiteLinks('/quarterly')).toBe('');
    expect(standardSiteLinks('/mergers/MN-01016')).toBe('');
  });

  it('names just the publication on the homepage', () => {
    setStandardSite(STATE);
    expect(standardSiteLinks('/')).toBe(`<link rel="site.standard.publication" href="${PUB}" />`);
  });

  it('reaches the page head', () => {
    setStandardSite(STATE);
    const html = renderPage('<head></head><div id="root"></div>', { path: '/quarterly/26Q3', title: 'T', description: 'D' }, '');
    expect(html.split('</head>')[0]).toContain(DOC);
  });
});
