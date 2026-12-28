# Protocol, version 2: how much of an LLM backtest on Fed days is memory?

Mehmet Tugsuz. Status: frozen on 26 December 2026, after the pilot and before any answer was compared with the market. It replaces version 1.

## 1. The question

A fund tests a language model on old Fed statements, and the backtest earns money. But the model may already know what happened after each meeting. How much of the profit is memory? And do the usual fixes work?

## 2. The trade

- At the close of the release day we buy or sell the 2-year Treasury note, based on the answer of the model. We close the trade 21 trading days later.
- The gain is counted in basis points of the yield. If the model says "higher" and the yield rises by 10 basis points, the gain is 10. All trades have the same size. Costs, carry and roll-down are left out.
- The statement does not say where the yield will be one month later. So a model that is right much more often than a simple rule must know the future.
- Meetings are at least 34 days apart, so the trades never overlap.

## 3. What the model sees

Every statement is shown in six versions. The question is always the same.

| Version | What it stands for |
|---|---|
| Text and date | The usual backtest |
| Only the date, no text | Memory alone |
| Text and date, with the order to forget the future | Fix 1: an instruction in the prompt |
| Text without the date | Fix 2: remove the date |
| Text hidden from a small model | Fix 3: entity neutering, the method of Engelberg, Manela, Mullins and Vulicevic |
| Card with twelve fixed answers | Fix 4: give the model features and no text |

## 4. What we ask

1. **One month (the main question).** How likely is it, in percent, that the 2-year yield is higher after 21 trading days? More than 50 means "higher".
2. **30 minutes.** How likely is it that the 2-year yield rose in the 30 minutes around the release? This shows if the model can read the text, and if it even remembers the first reaction. It is not a trade, because the window starts before the release.
3. **Tone.** From -10 (lower rates) to 10 (higher rates). It is used for the same monthly trade. This shows if a reading of the text carries the future too.

Questions 2 and 3 are asked for four versions: text and date, date alone, hidden text, card.

## 5. How a text is hidden

- Sonnet is told which meeting it has to hide. It replaces names, dates, numbers and events with tags. Then it writes the text again in new words.
- Haiku, a small model, guesses the date. If it finds the meeting (within 21 days), its clues go back to Sonnet, and the text is hidden again.
- The loop ends when three guesses in a row miss the meeting. There is no small limit on the rounds.
- The paper also checks with a small model. We then give the hidden text to a stronger model. This is the point of the test.

## 6. Models

| Model | Job |
|---|---|
| Claude Opus 5.6 | Main reader. It answers all questions. It also guesses the date of the hidden text. |
| Claude Haiku 5.5 | Checks the hidden text. Second reader for the main question. |
| Claude Sonnet 5.6 | Hides the texts and fills the cards. |

The training data of Opus end in October 2026, those of Haiku in June 2026. So almost every meeting in the sample can be in their memory.

## 7. Sample

221 scheduled statements, 29 September 1998 to 16 September 2026. The 20 pilot statements were used to build the prompts, so they are left out of the result and shown apart. The test uses the other **201 statements**. After 87 of them the yield was higher, after 114 lower.

Yields: the daily 2-year zero-coupon yield of the Federal Reserve Board staff (Gurkaynak, Sack and Wright). The 30-minute moves: the event database of the San Francisco Fed.

What a rule without a model gets on these 201 statements:

| Rule | Right, balanced | Gain per meeting | Sharpe ratio |
|---|---|---|---|
| Always "lower" | 50.0% | 2.2 | 0.25 |
| Raise: higher, cut: lower, hold: no trade | 52.9% | 2.9 | 0.43 |
| Always right | 100% | 17.5 | 2.78 |

"Balanced" is the mean of the hit rate on rises and the hit rate on falls. Always saying the same gives 50.

## 8. The main test

**Opus, hidden text, one month: is the balanced hit rate higher than it can be without memory?** One-sided, 5 percent.

The chance level comes from shuffling. The yield moves are dealt out again 10,000 times, but only among statements with the same decision (raise, cut or hold). So what the decision itself says about the next month is not counted as memory.

How often the test finds memory that is there: 36 percent of the time if Opus is right in 55 percent of the cases, 85 percent at 60, and 99 percent at 65. If there is no memory, it says yes in about 4 percent of the cases.

This is the only claim of significance. Everything else is reported with 90 percent intervals.

## 9. Also reported

- Gain per meeting and Sharpe ratio of each version, for Opus and for Haiku.
- How sure the model is, next to how often it is right. If it is right much more often than it says, it knows more than it admits.
- The usual backtest minus each other version. If the usual backtest earns money: the share of its profit that the date alone earns.
- The hidden texts in two groups: Opus finds the meeting, or not. The same for the right year. If the hits are only where Opus knows the date, this points to memory.
- The 30-minute question, the trade on the tone, and four periods.

## 10. What the results would mean

| Result | What it says to a fund |
|---|---|
| The date alone earns about as much as the usual backtest | The profit is memory. The text adds little. |
| The hidden text still knows the future | A check with a small model is not enough. The model that trades has to be the model that checks. |
| The usual backtest knows the future, the hidden text shows no sign of it | Hiding seems to work for Fed statements. |
| Nothing earns money, not even the date alone | Opus does not remember yields one month later. This backtest is safer than we think. |

## 11. The pilot

Twenty statements, run on 26 December 2026. No market data was used.

| Check | Limit | Result |
|---|---|---|
| Answers that the script cannot read | at most 2 percent | 0 of 520 |
| The decision can still be read in the hidden text | at least 18 of 20 | 20 of 20 |
| Opus gives the same direction three times | at least 80 percent | text and date 100, date alone 95, hidden text 95 |
| Each version gets both answers, "higher" and "lower" | at least 2 of 20 each | yes, in every version |
| Cost of the whole project | near 30 dollars | 3.07 dollars for the pilot, about 31 expected in all |

All checks passed. No prompt was changed. Two things were added before the freeze: the card also gets questions 2 and 3, and the report also shows how sure the model is.

Known at the freeze: the answers for the 20 pilot statements. They were compared with each other, not with the market. `score.py` was written and tested on made-up answers. It is run once, after the full run.

## 12. Limits

- One family of models and one market. Other models can remember more or less.
- An honest reader can also be a little better than a coin, because rates move in long cycles. The shuffling takes out the part that comes from the decision, not the part that comes from the tone. So a small gain is no proof of memory.
- Hiding also removes content. For the monthly question this matters little. For the 30 minutes it matters, so a lower score there can be lost content.
- This is a test of a backtest. It is not a trading strategy.

## 13. Changes after the freeze

None.

## Files

`ask.py` asks the models and never opens market data. `score.py` scores the answers. `sample.csv` has the 221 dates and decisions. `strong_texts.json` has the 20 pilot texts that were hidden from Opus itself (the loop of 24 December). They get the main question too, but 20 are too few for a conclusion.

The scripts at the freeze (md5): `ask.py` c35c14b0cfa547042d7f4f60f1ff30f5, `score.py` 467697de78256bcfe6916e92b21b4a57.
