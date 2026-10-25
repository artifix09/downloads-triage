# 08 Milestone reports and review

The project manager (the architect) evaluates every milestone. A milestone is not done until its report passes review.

## The report Claude Code must write
Put it in the pull request description and copy it into docs/07-progress.md. Use these headings, in this order:

1. Milestone: id and name.
2. What was built: a short list of components, each linked to the spec section it implements (for example 03-harness-spec, G1).
3. Acceptance checks: every check from docs/05-milestones.md, marked pass or fail, with the test name that proves it.
4. Eval scorecard: the full table from docs/06-testing.md with the numbers from this run, the mode (rule-only, mock or local model), and the fixture seed.
5. Guards touched: which of G1 to G11 were added or changed, and the test for each.
6. Deviations: anything that differs from the spec, and why. Write "none" if there are none.
7. New dependencies: the name and the reason. Each one needs approval.
8. Known gaps and risks: what is not covered yet.
9. Open questions for the owner or the architect.
10. Next step.

Rules for the report:
- Claims must point to evidence: a test name, a CI run, or a journal excerpt. The agent's own summary is a claim, not proof.
- Never round a failing number up. Report every failure as it happened.
- If a check was skipped, say so and say why.

## How the project manager evaluates
| Area | Check | Blocking? |
|------|-------|-----------|
| Scope | Only the milestone's goal was built, with nothing from later milestones and nothing out of scope | Yes |
| Safety rules | No delete tool, no shell, writes only in the executor, paths resolved, guards in code and not in prompts | Yes |
| Evidence | Every acceptance check has a passing test, and CI is green on Windows and Linux | Yes |
| Scorecard | Meets the pass marks for this milestone, and no number is worse than the last milestone | Yes |
| Traceability | Every file operation and guard decision is journaled | Yes |
| Spec match | Behaviour matches docs/03, and any deviation is explained and approved | Yes |
| Dependencies | Only the allowed list, or approved additions | Yes |
| Tests | Tests were written from the acceptance checks. No test was skipped, weakened or deleted to get green | Yes |
| Code health | Readable, small modules, matches the layout in CLAUDE.md | No (comment only) |
| Docs | Progress log updated, and new decisions recorded | No (must fix before the next milestone) |

## Verdicts
- Accept: ready for the owner to merge.
- Accept with fixes: small, non-blocking items. Fix them in the same pull request before merge.
- Rework: a blocking check failed. Return it with the exact failing items, the spec references, and what a pass looks like.
- Escalate: the spec seems wrong, or a decision is needed. The question goes to the owner, and work pauses on that item.

The project manager reruns the eval independently before accepting M2, M5 and M9, and does not rely on the reported numbers alone.
