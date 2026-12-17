## Do the accepted fixes really work? (Objective 3, Step 6: automatic labels)

Every attempt that axe-core accepted in Step 5 (1037 attempts; capture artifacts left out) was checked again by `src/label_repairs.py`, comparing the control copy with the repaired copy offline: Chromium's accessibility tree (name, role, hidden), keyboard focus, HTML_CodeSniffer (Pa11y's engine, WCAG2AA errors) on the element, and a screenshot of the element. Any problem = **fails**.

| model | rule fixed per axe-core (incl. new issue) | works | fails | works % of these | works % of all 578 attempts |
|---|---|---|---|---|---|
| gemma2:9b | 311 | 236 | 75 | 76% | 41% |
| llama3.1:8b | 361 | 269 | 92 | 75% | 47% |
| qwen2.5-coder:7b | 365 | 283 | 82 | 78% | 49% |
| **all** | 1037 | 788 | 249 | 76% | 45% |

Why accepted fixes fail (an attempt can have several reasons):

- element looks different: 97
- visible text changed: 89
- axe-core found a new problem: 43
- an interactive control disappeared: 27
- content hidden from screen readers: 26
- new interactive role, but not reachable by keyboard: 12
- element disappeared: 12
- meaningless name (e.g. 'image', 'icon', a file name): 12
- second checker: same criterion still fails: 11
- second checker: new error: 6
- keyboard access lost: 6
- layout changed (contrast fix): 1

Works share per rule (rules with at least 10 accepted attempts):

| rule | accepted | works |
|---|---|---|
| aria-allowed-attr | 36 | 83% |
| aria-command-name | 23 | 96% |
| aria-hidden-focus | 24 | 100% |
| aria-prohibited-attr | 25 | 32% |
| aria-required-parent | 28 | 25% |
| button-name | 22 | 45% |
| color-contrast | 396 | 95% |
| image-alt | 60 | 58% |
| label-content-name-mismatch | 108 | 76% |
| link-in-text-block | 45 | 100% |
| link-name | 87 | 48% |
| list | 45 | 71% |
| listitem | 45 | 4% |
| role-img-alt | 27 | 63% |
| select-name | 13 | 92% |

These labels are automatic. How far they agree with a person is measured on 150 attempts (see 'Human check' below, once done). Chart: `charts/labels_works_per_model.png`.
