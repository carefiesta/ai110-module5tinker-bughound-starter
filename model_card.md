# BugHound Mini Model Card (Reflection)

Filled out after running BugHound in **both** modes (Heuristic and Gemini).

---

## 1) What is this system?

**Name:** BugHound

**Purpose:** BugHound looks at a short Python snippet, lists possible issues, proposes a fix, and then scores how risky that fix is before it decides whether the change can be applied automatically or should wait for a person to review it.

**Intended users:** Students in this course who are learning how an agent-style tool is put together, and how safety checks can override a model when the result looks unsafe.

---

## 2) How does it work?

BugHound follows five steps:

1. **Plan.** It starts a short "scan and propose a fix" workflow and writes that to the trace.
2. **Analyze.** In Heuristic only mode, it uses simple rules: it flags `print(` statements, bare `except:` blocks, and `TODO` comments. In Gemini mode, it sends the snippet to the model with a prompt that asks for a JSON list of issues. If the model output is not valid JSON, if an issue is missing a type or message, or if the severity is not Low, Medium, or High, BugHound ignores that output and falls back to the same heuristic rules.
3. **Act.** If issues were found, it proposes a fix. Offline, the heuristic fixer changes bare `except:` blocks and swaps `print(` for `logging.info(`. In Gemini mode, the model rewrites the file. If the model call fails or returns an empty rewrite, BugHound falls back to the heuristic fixer.
4. **Test.** A local risk scorer (not the model) looks at the original code, the proposed fix, and the issue list. It lowers the score for high or medium issues, missing returns, large cuts, and over-editing (when most lines change or many new lines are added).
5. **Reflect.** Auto-fix is allowed only when the risk level is low, every issue is Low severity, and the fix was not an over-edit. Medium or high issues always ask for human review, even if the numeric score still looks "low."

The first Gemini model names I tried (`gemini-flash-lite-latest`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.0-flash`, and `gemini-2.0-flash-lite`) all returned a 404 NOT_FOUND error. The API message said to use a current name, so I changed the default to `gemini-3.5-flash-lite`. After that change, Gemini mode ran successfully on two sample files. I did not invent any model output.

---

## 3) Inputs and outputs

**Inputs:**

- I ran the four files in `sample_code/`: `cleanish.py` (a small, already-clean function), `print_spam.py` (several print statements), `flaky_try_except.py` (a bare `except:`), and `mixed_issues.py` (a TODO, a print, and a bare `except:`).
- I also tried a few weird cases: an empty snippet, comments only, and a short function whose only issue was a TODO comment.
- All of these were short functions, not full programs. Gemini mode was run for real on `print_spam.py` and `mixed_issues.py` after the model name was updated.

**Outputs:**

- Heuristic mode on `cleanish.py` found no issues and left the code unchanged (score 100, auto-fix allowed).
- Heuristic mode on `print_spam.py` found one Low "Code Quality" issue and replaced every `print(` with `logging.info(` (score 95, auto-fix allowed).
- Heuristic mode on `mixed_issues.py` found all three patterns (Low, High, and Medium). It added logging, changed the bare `except:`, and left the TODO in place (score 30, high risk, auto-fix refused).
- Gemini mode on `print_spam.py` also flagged the prints (as Maintainability, Low, score 95) and was willing to auto-apply its fix.
- Gemini mode on `mixed_issues.py` found three issues, including a High bare-`except` finding (score 45, medium risk, auto-fix refused).
- An empty snippet is a special case: the agent returns the empty text, and the risk report says "No fix was produced" (score 0, auto-fix refused).

---

## 4) Reliability and safety rules

**Rule 1: Missing return statements**

- **What it checks:** If the original code contains `return` and the proposed fix does not, the score drops by 30.
- **Why it matters:** Removing a return can change what a function gives back to the caller, which is a behavior change, not just a style edit.
- **False positive:** A rewrite might move the return to a helper function, so the word `return` disappears from this snippet even though the program still returns a value later.
- **False negative:** The fixer could keep a `return` but change the value (for example, `return data` becoming `return None`). The rule would not notice that.

**Rule 2: Over-editing**

- **What it checks:** If the fixed file is less than 50% similar to the original lines, or if it adds 8 or more lines, the score drops by 25 and auto-fix is blocked.
- **Why it matters:** A large rewrite is harder to review and is more likely to change behavior in ways the issue list never mentioned.
- **False positive:** A tiny file might need a few honest lines (for example, adding `import logging` and a short comment) and could look like a big change just because the original was short.
- **False negative:** The fixer could change the meaning of many lines while keeping the same number of lines and enough wording to stay above the 50% similarity cutoff.

I also tightened auto-fix so that Medium or High issues always need a person, even when the score is still in the "low" range. On a TODO-only snippet, the score stayed 80 (level low), but auto-fix changed from yes to no after that rule.

---

## 5) Observed failure modes

**1. A missed issue (empty input looks like a failed fix)**

When I gave BugHound an empty snippet, the analyzer correctly found no issues and returned the original (empty) text. The risk scorer then treated that empty output as "No fix was produced," scored it 0, and refused auto-fix. That message is misleading. Nothing actually failed; there was just no code to review. A similar gap is that the heuristic rules never look for missing context managers. In `flaky_try_except.py`, the file is opened by hand and might not be closed if an error happens, but BugHound only reported the bare `except:`.

**2. A risky or incomplete fix (Gemini on `print_spam.py`)**

Gemini correctly said the file used print statements, but the rewrite only changed the verbose debug print to `logger.debug(...)`. It left `print("Hello", name)` and `print("Welcome!")` in the function, then the risk report still allowed auto-fix (score 95). If this were applied automatically, the original issue would still be in the file. The heuristic fixer has a different problem on the same input: it rewrites `print("Hello", name)` to `logging.info("Hello", name)`, which is not quite how the logging function is meant to be called. In both cases, the "fix" should not be trusted without a quick human look.

A second risky rewrite showed up on `mixed_issues.py` in Gemini mode: the model deleted the TODO comment entirely instead of leaving a note for the next person. Auto-fix was already refused because of the High severity issue, which was the right call.

---

## 6) Heuristic vs Gemini comparison

- **What Gemini detected that heuristics did not:** On `mixed_issues.py`, Gemini's High issue message was more specific. It explained that a bare `except:` can also catch things like `KeyboardInterrupt`, not just normal errors. Heuristics used a shorter, generic message.
- **What heuristics caught consistently:** The same three patterns every time: `print(`, bare `except:`, and `TODO`. On `mixed_issues.py`, heuristics labeled the TODO as Medium. Gemini labeled that same TODO as Low, which would have been easier to auto-apply if the High issue had not also been present.
- **How the proposed fixes differed:** Heuristics on `print_spam.py` replaced every print. Gemini only replaced the verbose one and left the user-facing prints. On `mixed_issues.py`, both versions added logging and narrowed the bare `except:`. Heuristics kept the TODO and added a short comment in the `except` block. Gemini removed the TODO and used `except Exception:` without a comment.
- **Did the risk scorer agree with my intuition?** Yes on `mixed_issues.py`: both modes refused auto-fix, which I agree with because control flow changed. No on Gemini's `print_spam.py` fix: the scorer allowed auto-fix, but I would not merge that change because two of the prints were still there.

---

## 7) Human-in-the-loop decision

BugHound should refuse to auto-fix when a High or Medium issue is present, or when the proposed fix still contains the same problem it claimed to solve (for example, `print(` is still in the file after a "replace prints" fix).

I already implemented the first trigger in `reliability/risk_assessor.py`. The second trigger would also belong there: after the fix is produced, check whether a reported issue pattern is still in the code, raise the risk, and set `should_autofix` to false.

The tool should show a message like: "This fix still looks incomplete, so it was not applied automatically. Please review the diff before using it."

The TODO-only run is a clear example of why this matters. Before the tighter policy, BugHound was ready to auto-apply a "fix" that did not change the file at all (score 80, auto-fix yes). After the change, the score was still 80, but auto-fix was no and the report asked for human review.

---

## 8) Improvement idea

A low-complexity improvement would be an "issue still present" check in the risk scorer. If the issue list mentions prints, a bare `except:`, or a TODO, and that same pattern is still in the fixed code, lower the score and refuse auto-fix.

This would have blocked the Gemini `print_spam.py` result, where auto-fix was allowed even though two print statements were left behind. It does not need a new model call, and it can be tested with a small fake client that returns a partial rewrite.
