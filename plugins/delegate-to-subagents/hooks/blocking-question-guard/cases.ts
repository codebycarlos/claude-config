export type Case = [boolean, string, string, Array<{ kind: 'say'; text: string } | { kind: 'tool'; name: string; params: Record<string, unknown> }>]

// Ported from tests/test-blocking-question-guard.py: [fires, name, author message, what the turn did].
// Two cases are dropped: the mid-turn promise (turn.complete only fires at the end) and the
// promise that survives a Stop hook bounce (a mod has no bounce).
export const CASES: Case[] = [
  [
    true,
    "part of the job done, the rest handed back as an offer",
    "push all changes on the stack, rebased onto latest main",
    [
      {
        "kind": "tool",
        "name": "Bash",
        "params": {
          "command": "git rebase --onto abc def my-branch"
        }
      },
      {
        "kind": "say",
        "text": "Stopped mid-rebase. Layers 1 to 5 are rebased.\n\nSay go and I will resolve both, finish the cascade and push every branch.\n\nTwo other things. I will open the diffs in Zed once the push is done."
      }
    ]
  ],
  [
    false,
    "the offered action is the risky one the rules say to confirm",
    "tidy the branch",
    [
      {
        "kind": "tool",
        "name": "Bash",
        "params": {
          "command": "git rebase -i --autosquash main"
        }
      },
      {
        "kind": "say",
        "text": "Squashed the three fixups.\n\nSay the word and I will force-push it over the reviewed branch."
      }
    ]
  ],
  [
    true,
    "say the word on extra work still hands the job back",
    "fix the failing test",
    [
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "a.test.ts"
        }
      },
      {
        "kind": "say",
        "text": "Fixed, the suite is green.\n\nThere are four more files with the same pattern. Say the word and I can sweep those too."
      }
    ]
  ],
  [
    true,
    "say the word after a change, no unfinished wording",
    "fix the hook",
    [
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "h.py"
        }
      },
      {
        "kind": "say",
        "text": "Updated the hook. Say the word and I'll deploy it."
      }
    ]
  ],
  [
    true,
    "just say, with the offer in an earlier paragraph",
    "fix the hook",
    [
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "h.py"
        }
      },
      {
        "kind": "say",
        "text": "Updated the hook.\n\nIf you want the tests updated too, just say.\n\nThe suite is green."
      }
    ]
  ],
  [
    false,
    "the phrase quoted while discussing it",
    "add the phrase to the hook",
    [
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "h.py"
        }
      },
      {
        "kind": "say",
        "text": "The hook now blocks \"say the word and I will\" and `just say`."
      }
    ]
  ],
  [
    true,
    "an instruction answered with a question and no work",
    "can you update the comments in line with this",
    [
      {
        "kind": "say",
        "text": "They are submitted now. Which do you want?"
      }
    ]
  ],
  [
    false,
    "the work was done first",
    "update the comments",
    [
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "a.md"
        }
      },
      {
        "kind": "say",
        "text": "Done. Anything else?"
      }
    ]
  ],
  [
    false,
    "no question at the end",
    "update the comments",
    [
      {
        "kind": "say",
        "text": "Rewrote all ten."
      }
    ]
  ],
  [
    false,
    "he asked the question himself",
    "why does this render an anchor?",
    [
      {
        "kind": "say",
        "text": "Because isSpaPath returns a boolean. Want it as a comment?"
      }
    ]
  ],
  [
    false,
    "a post through gh counts as work",
    "post the comment",
    [
      {
        "kind": "tool",
        "name": "Bash",
        "params": {
          "command": "gh api --method POST /repos/o/r/pulls/1/reviews --input p.json"
        }
      },
      {
        "kind": "say",
        "text": "Up. Submit it?"
      }
    ]
  ],
  [
    true,
    "an offer with no question mark",
    "review the commits, they should be atomic",
    [
      {
        "kind": "say",
        "text": "Three moves would do it.\n\nThat leaves seven commits, each reviewable on its own. Say the word and I will do it."
      }
    ]
  ],
  [
    true,
    "a choice offered on commissioned work",
    "rebase 6/12 and resolve the conflicts",
    [
      {
        "kind": "say",
        "text": "Conflicts are in two files.\n\nWant them pushed, or do you want to read the diff first?"
      }
    ]
  ],
  [
    false,
    "a confirmation before a force push stands",
    "rebase 6/12 and resolve the conflicts",
    [
      {
        "kind": "say",
        "text": "The paragraph is in nine branches, so removing it means force-pushing nine. Go?"
      }
    ]
  ],
  [
    false,
    "a confirmation before spending stands",
    "run the eval over the German set",
    [
      {
        "kind": "say",
        "text": "This runs 340 phrases against Gemini, about 340 calls and about 300k tokens. Go ahead?"
      }
    ]
  ],
  [
    true,
    "the reply ends on a promise",
    "did you get 4/12 to a good state and how are the fixes for 5/12",
    [
      {
        "kind": "tool",
        "name": "Bash",
        "params": {
          "command": "git log -1 origin/ab-942 | cat"
        }
      },
      {
        "kind": "say",
        "text": "Neither is done.\n\nI will do the other three and come back to you on that one."
      }
    ]
  ],
  [
    true,
    "a promise, then the turn ends on a side question",
    "give me the link in slack to that previous prototype",
    [
      {
        "kind": "tool",
        "name": "Bash",
        "params": {
          "command": "grep -rn prototype notes.md"
        }
      },
      {
        "kind": "say",
        "text": "It is the prototype-redesign thread.\n\nOn to the 5/12 fixes."
      }
    ]
  ],
  [
    false,
    "the promise was kept",
    "did you get 4/12 to a good state",
    [
      {
        "kind": "say",
        "text": "Not yet. I will do the other three now."
      },
      {
        "kind": "tool",
        "name": "Edit",
        "params": {
          "file_path": "README.md"
        }
      },
      {
        "kind": "say",
        "text": "Done: README, the rename and both commit bodies."
      }
    ]
  ],
  [
    false,
    "the work was called off",
    "stop, leave 5/12 for now, what is the branch name",
    [
      {
        "kind": "say",
        "text": "ab-942-native-helper.\n\nI will pick 5/12 up when you say."
      }
    ]
  ],
  [
    false,
    "a plain answer to a plain question",
    "why does this render an anchor?",
    [
      {
        "kind": "say",
        "text": "Because isSpaPath returns a boolean, and the anchor branch runs on true."
      }
    ]
  ],
  [
    true,
    "a check named and left unrun",
    "what is the alternative",
    [
      {
        "kind": "say",
        "text": "Fresh signups only. One thing I haven't checked is how quick signing up is on a review app, because the signup goes through the pricing page."
      }
    ]
  ],
  [
    true,
    "an unverified path relayed as a finding",
    "review the backfill",
    [
      {
        "kind": "say",
        "text": "Two paths increment it. One Doorkeeper path is unverified."
      }
    ]
  ],
  [
    true,
    "a check not yet run, in the past tense",
    "is the flag read on desktop",
    [
      {
        "kind": "say",
        "text": "It reads from me. We did not test the restored-session path."
      }
    ]
  ],
  [
    false,
    "the blocker is named",
    "does it work on the review app",
    [
      {
        "kind": "say",
        "text": "I haven't tested it on the review app because I can't reach the cluster from here."
      }
    ]
  ],
  [
    false,
    "the phrase quoted while discussing it",
    "add this phrasing to the hook",
    [
      {
        "kind": "say",
        "text": "The hook now catches `I haven't checked` and every form of it."
      }
    ]
  ],
  [
    false,
    "a future-tense fact is not a promise",
    "what happens on the next release?",
    [
      {
        "kind": "say",
        "text": "The helper ships inside the installer and the old fallback goes once it proves itself."
      }
    ]
  ]
]
