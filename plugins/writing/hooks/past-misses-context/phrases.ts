export type Phrase = { name: string; pattern: RegExp; hit: string; miss: string }

export const PHRASES: readonly Phrase[] = [
  { name: 'not what I asked', pattern: /\bnot what i (asked|wanted|meant)\b/i, hit: 'This is not what I asked for', miss: 'Tell me what I asked for yesterday' },
  { name: 'this is wrong', pattern: /\b(this|that|it) (is|was|looks) wrong\b/i, hit: 'This is wrong, the count is off', miss: 'Is the weekday wrong-footed here?' },
  { name: 'why did you', pattern: /\bwhy (did|would) you\b/i, hit: 'Why did you delete that file?', miss: 'Why not delete that file?' },
  { name: "that's horrific", pattern: /\b(that'?s|this is|it'?s) (horrific|terrible|awful|garbage|rubbish)\b/i, hit: "That's horrific", miss: 'The horrific film opens tonight' },
  { name: 'you keep', pattern: /\byou keep\b/i, hit: 'You keep adding comments', miss: 'Keep the comments as they are' },
  { name: 'again', pattern: /\b(you|it|that) (did|made|missed|broke|ignored|forgot)\b[^.?!]{0,40}\bagain\b|\bsame (mistake|thing|error) again\b/i, hit: 'You did it again', miss: 'Write it again with the title' },
  { name: 'should have caught', pattern: /\b(you )?should(n'?t)? have (caught|noticed|known|checked|done)\b/i, hit: 'You should have caught that', miss: 'We should have lunch' },
  { name: 'sounds like a model', pattern: /\bsounds? like (a model|an? ai|a robot|chatgpt)\b|\b(ai-sounding|robotic|slop)\b/i, hit: 'That sounds like a model wrote it', miss: 'That sounds like a plan' },
  { name: 'stop recurring', pattern: /\bhow (do|can) we (stop|prevent) (this|that|it)\b|\bnever (do|make) (this|that) again\b/i, hit: 'How do we stop this happening', miss: 'How do we deploy this' },
  { name: 'postmortem', pattern: /\bpost-?mortem\b/i, hit: 'Run a postmortem on that commit', miss: 'Run the tests on that commit' },
]

export function matched(text: string): string[] {
  return PHRASES.filter(p => p.pattern.test(text)).map(p => p.name)
}
