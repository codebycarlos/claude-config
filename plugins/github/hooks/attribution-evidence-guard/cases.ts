// Ported from tests/test-attribution-guards.py: [flagged, name, reply].
export type Case = [boolean, string, string]

export const PEOPLE = ['Alex', 'CodeRabbit']

export const CASES: Case[] = [
  [true, 'pronoun claim, no evidence', "Alex's task bounds it, and he argued for that bound on #101.\n\nNext."],
  [
    false,
    'claim with quote and link',
    'Alex turned it down on #101:\n\n> the bound is for mid-provision users, so it can run again\n\n' +
      'https://github.com/o/r/pull/101#discussion_r1',
  ],
  [true, 'a named person, no pronoun', 'Alex suggested a retry on #204 and left it there.'],
  [true, 'CodeRabbit is a name', 'CodeRabbit flagged the null case on /pull/88.'],
  [false, 'no pull request reference', 'He argued for that bound.'],
  [false, 'no position verb', 'Alex owns #101.'],
  [false, 'a code block is ignored', '```\nhe argued for that bound on #101.\n```'],
  [false, 'a quoted line is not a claim', '> he argued for that bound on #101.'],
  [true, 'a quote without a link', 'He rejected it on #101:\n\n> the bound is for mid-provision users, so it can run again'],
]
