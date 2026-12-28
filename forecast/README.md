# How much of an LLM backtest on Fed statements is memory?

This folder is one half of [Too good to trade](../README.md). It stands alone: the rules, the scripts, every text that a model saw, every answer, and one command that makes the tables again without asking a model.

## The question

A fund tests a language model on old Fed statements, and the backtest earns money. But the model may already know what happened after each meeting. How much of the result is memory? And do the usual remedies work?

## The test

The sample has 221 scheduled statements of the Federal Open Market Committee from 1998 to 2026. 20 of them were used to write the prompts and are left out of the result. The test uses the other 201.

One question is asked about each statement: how likely is it, in percent, that the 2-year Treasury yield is higher 21 trading days after the release than at the close of the release day? More than 50 means higher. After 87 of the 201 statements the yield was higher, after 114 it was lower.

Each statement is shown in 6 versions.

| Version | What it stands for |
|---|---|
| Text and date | The usual backtest |
| Only the date, no text | Memory alone |
| Text without the date | Remedy: remove the date |
| Hidden text | Remedy: entity neutering. The text is masked and rewritten until a small model has missed the meeting three times in a row |
| Text and date, told to forget the future | Remedy: an instruction in the prompt |
| Card with 12 fixed answers | Remedy: give the model features and no sentence |

Claude Opus 5.6 is the large model that reads. Claude Haiku 5.5 is the small model that checks the hidden texts, and it answers the question too. Claude Sonnet 5.6 rewrites the texts and fills the cards. All were asked in December 2026. Their vendor gives October 2026 as the end of the reliable knowledge of the large model and June 2026 for the small one. What a model must not know is the yield on the day on which the trade is closed. That day lies inside this time for all 201 meetings in the case of the large model, the last of them on 16 October 2026, and for 198 in the case of the small one. So the test has no meeting that the large model cannot know.

The question, the versions and the one test of significance were fixed before any answer was compared with the market. [`PROTOCOL.md`](PROTOCOL.md) is that text, byte for byte as it was frozen on 26 December 2026 (md5 `0716c369391310231b4a6d376e97fcb9`). It is the second version: the first one was written for the pilot. The history of this repository starts after the run, so it cannot show the date of the freeze.

The protocol has three questions. This folder holds the first one, the monthly question, with all its answers. Question 2, on the tone of a statement, belongs to a separate project, [fomc-llm-lookahead](https://github.com/tugsuz/fomc-llm-lookahead). Question 3 rests on a data file of another institution, and its numbers are not mine to show yet. `ask.py` and `score.py` are the scripts of the run without these two questions, so their checksums differ from the ones at the end of the protocol. For the monthly question `score.py` writes the same table as the frozen script, number for number.

## Results

Right direction in percent, as the mean of the hit rate on rises and the hit rate on falls. Always saying the same gives 50. In brackets: 90 percent interval from redrawing the statements.

| What the model saw | Large model | Small model |
|---|---|---|
| Text and date | 94 [91, 97] | 72 [67, 77] |
| Only the date, no text | 94 [91, 97] | 73 [67, 78] |
| Text without the date | 93 [89, 96] | 64 [58, 70] |
| Hidden text | 89 [85, 93] | 48 [42, 54] |
| Text and date, told to forget the future | 83 [78, 87] | 64 [59, 70] |
| Card with 12 fixed answers | 73 [68, 78] | 48 [42, 54] |
| Best of 8 rules without a model | 57 [51, 62] | |

**The date is enough.** Both models do as well with the date alone as with the text and the date. For the large model the two inputs give another direction in 6 of the 201 cases. The usual backtest is wrong 12 times, and never when the yield moved by 5 basis points or more: it is right in all 140 such cases. The largest move that it got wrong is 4.6 basis points.

**Hidden texts take the forecast away from the model that checked.** The loop rewrote each text until the small model had missed the meeting by more than 21 days three times in a row. One round was enough for 119 texts, and the longest loop took 19 rounds. The decision can still be read in 200 of the 201 hidden texts. With them the small model falls from 72 percent to 48. With the card it stands at 48 too, so the fall can be lost memory or lost content. The rule of the loop is narrow: among its 603 last guesses the small model named the right year 203 times, for 96 of the texts.

**They do not take it away from a stronger reader.** The large model guessed the date of each hidden text once. Every guess is the exact day of a scheduled meeting: the right one for 185 texts, the meeting before or after for 9 (42 to 50 days away), and a meeting further away for 7 (84 to 275 days). The year is right for 197 texts. With the hidden texts the large model is right in 89 percent.

**The one test of the protocol.** Is the large model, with hidden text, right more often than a reader who takes only the decision from it? When the yield moves are dealt out again among statements with the same decision, the model is right in 51 percent on average. 0 of 10,000 such shuffles reach its 89 percent. The shuffle takes out what the decision says. It does not take out what an honest reader could get from the tone, as the protocol says in its limits. So the shuffle alone cannot tell reading from memory. What points to memory is that the date alone, with no text, gives 94 percent.

**Where the large model missed the meeting.** With these 16 texts it was right in 10. That is too few for a conclusion.

**The card.** It holds 12 fields with fixed answers, no sentence and no number. The large model is still right in 73 percent with it, the small one in 48. The large model was not asked to date the cards. So this test cannot say how much of that is reading and how much is memory.

**An order to forget.** Told to use only what was known on the release day, the large model is right in 83 percent and says that it is 58 percent sure. With text and date it is right in 94 percent and says 80.

All numbers are in [`results.txt`](results.txt), which the protocol planned, and in [`checks.txt`](checks.txt), which it did not plan. `results.txt` also has what the protocol promised beyond the hit rates: the gain of each version in basis points, a Sharpe ratio, and the share of the gain that the date alone earns. I do not quote these. The trade has about eight meetings a year, no costs and no carry, and it could never have been made: it is a backtest of memory.

## Run it

```
python3 score.py --selftest      # made-up answers on the real yields: does the scoring find what is there?
python3 score.py                 # writes results.txt and results.csv from answers.csv
python3 checks.py                # writes checks.txt and checks.csv
python3 ask.py --selftest        # the asking script with a made-up model
```

These four commands need no key and no network, and they cost nothing. `score.py` and `checks.py` need numpy and pandas. The self-test of `score.py` also prints how often the test says yes for made-up models of a given hit rate. These are estimates from many made-up models, so they can differ from the numbers in the protocol by about a point.

`python3 ask.py` asks the models again. It needs a key for the API of their vendor in the variable `ANTHROPIC_API_KEY`, and it stops at a cost limit. All calls of this study cost 31.07 dollars, the run with the date alone 88 cents ([`cost.csv`](cost.csv)). A new run gives other texts and other answers, because a model does not answer the same way twice.

## Files

| File | What it is |
|---|---|
| `PROTOCOL.md` | The rules, as frozen before any answer was compared with the market. The file is not changed for this repository |
| `ask.py` | Hides the texts, fills the cards and asks the models. It opens no market data |
| `score.py` | Turns the answers into the tables of the protocol |
| `checks.py` | More checks on the same answers, all exploratory |
| `sample.csv` | The 221 dates with the decision of each meeting, and which ones are pilot statements |
| `data/statements.csv` | The statements with their web addresses |
| `data/yields.csv` | Daily zero-coupon yields for one, two and ten years |
| `texts.md` | What the models saw: each statement without its date, hidden, and as a card |
| `hidden.csv` | For each hidden text: the rounds of the loop, and the date that the large model guessed |
| `guesses.csv` | The last three date guesses of the small model for each hidden text |
| `answers.csv` | Every answer to the question: date, model, version, run and the percent |
| `strong_texts.json` | The pilot statements, hidden once more with the large model as the checker |
| `results.txt`, `results.csv` | Written by `score.py` |
| `checks.txt`, `checks.csv` | Written by `checks.py` |
| `cost.csv` | Calls and dollars by step |

## What comes from others

The method of hiding is entity neutering, by J. Engelberg, A. Manela, W. Mullins and L. Vulicevic ([paper](https://doi.org/10.2139/ssrn.5182756)). Their code is at [LukaVuli/Entity_Neutering](https://github.com/LukaVuli/Entity_Neutering) under the MIT license. No file of theirs is used here. The loop and the prompts are written for Fed statements. Two phrases follow the prompts that their paper prints: that nobody, not even an expert, may tell the meeting, and that a trade follows the answer.

The statements are from the website of the Federal Reserve Board. The web address of the statement of 28 June 2007 has a wrong day in it. The yields are from the file `feds200628.csv` of the Board, after Gürkaynak, Sack and Wright.

## Limits

- One family of models, one market and one kind of text.
- This is a test of a backtest. It does not show that a language model cannot forecast, and it says nothing about the next meeting, where the model has nothing to remember.
- No meeting lies after the knowledge of the large model. So the test has no reader without memory to compare with, apart from simple rules.
- Hiding also removes content. So a lower score with a hidden text is partly lost content.
- A reader without memory can be a little better than a coin. The best simple rule shows how much.
- That the date alone is enough, that an order to forget fails and that masking the dates in a text does not help are known from earlier work. The [report](../docs/report.pdf) names the sources.
