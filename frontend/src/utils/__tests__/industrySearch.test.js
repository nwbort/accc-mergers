import { describe, expect, it } from 'vitest';
import { matchIndustries } from '../industrySearch';

const DATA = {
  industries: [
    { code: '4123', name: 'Liquor Retailing', merger_count: 37 },
    { code: '5212', name: 'Port and Water Transport Terminal Operations', merger_count: 4 },
    { code: '4610', name: 'Road Freight Transport', merger_count: 9 },
    { code: '67', name: 'Property Operators and Real Estate Services', merger_count: 2 },
  ],
  broader: [
    { code: 'G', name: 'Retail Trade', level: 'division', merger_count: 140 },
    { code: '67', name: 'Property Operators and Real Estate Services', level: 'subdivision', merger_count: 90 },
  ],
};
const codes = (...args) => matchIndustries(DATA, ...args).map((i) => i.code);

describe('matchIndustries', () => {
  it('lists broader levels among the tagged industries, busiest first', () => {
    expect(codes('retail')).toEqual(['G', '4123']);
  });

  it('matches from the start of a word, in any order', () => {
    expect(codes('port')).toEqual(['5212']);
    expect(codes('transport road')).toEqual(['4610']);
  });

  it('takes the whole-subtree count where a code is in both lists', () => {
    expect(matchIndustries(DATA, 'property')).toEqual([DATA.broader[1]]);
  });

  it('reads a number as a code, and ignores a merger id', () => {
    expect(codes('412')).toEqual(['4123']);
    expect(codes('MN-01016')).toEqual([]);
  });

  it('says nothing for a word barely begun, or before the data is in', () => {
    expect(codes('re')).toEqual([]);
    expect(matchIndustries(null, 'retail')).toEqual([]);
  });

  it('keeps to the filtered division, which is itself the match with no search', () => {
    expect(codes('', 'G')).toEqual(['G']);
    expect(codes('transport', 'G')).toEqual([]);
    expect(codes('liquor', 'G')).toEqual(['4123']);
    expect(codes('')).toEqual([]);
  });

  it('copes with data generated before the broader levels were added', () => {
    expect(matchIndustries({ industries: DATA.industries }, 'liquor')).toHaveLength(1);
  });

  it('treats hyphens and brackets as word breaks in both the query and the name', () => {
    const data = {
      industries: [
        { code: '3020', name: 'Non-Residential Building Construction', merger_count: 3 },
        { code: '5420', name: 'Software Publishing (except Internet)', merger_count: 1 },
      ],
    };
    const c = (q) => matchIndustries(data, q).map((i) => i.code);
    expect(c('non-residential')).toEqual(['3020']);
    expect(c('residential')).toEqual(['3020']);
    expect(c('except')).toEqual(['5420']);
  });

  it('does not show a directly tagged ancestor beside its broader entry twice', () => {
    // Subdivision 27 tagged directly (count 1) while `broader` deliberately
    // leaves it out in favour of the same-named class 2700.
    const data = {
      industries: [
        { code: '27', name: 'Gas Supply', merger_count: 1 },
        { code: '2700', name: 'Gas Supply', merger_count: 2 },
      ],
      broader: [{ code: 'D', name: 'Electricity, Gas, Water and Waste Services', level: 'division', merger_count: 30 }],
    };
    expect(matchIndustries(data, 'gas').map((i) => i.code)).toEqual(['D', '2700']);
  });
});
