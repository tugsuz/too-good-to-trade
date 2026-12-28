# How much of an LLM backtest on Fed statements is memory?

This folder is one half of [Too good to trade](../README.md). It stands alone: the rules, the scripts, every text that a model saw, every answer, and one command that makes the tables again without asking a model.

## The question

A fund tests a language model on old Fed statements, and the backtest earns money. But the model may already know what happened after each meeting. How much of the result is memory? And do the usual remedies work?

## The test

The sample has <<forecast_all_statements|d>> scheduled statements of the Federal Open Market Committee from <<forecast_first_year|d>> to <<forecast_last_year|d>>. <<forecast_pilot_statements|d>> of them were used to write the prompts and are left out of the result. The test uses the other <<forecast_statements|.0f>>.

One question is asked about each statement: how likely is it, in percent, that the 2-year Treasury yield is higher <<forecast_trading_days|d>> trading days after the release than at the close of the release day? More than 50 means higher. After <<forecast_yield_higher|.0f>> of the <<forecast_statements|.0f>> statements the yield was higher, after <<forecast_yield_lower|.0f>> it was lower.

Each statement is shown in <<forecast_versions|d>> versions.

| Version | What it stands for |
|---|---|
| Text and date | The usual backtest |
| Only the date, no text | Memory alone |
| Text without the date | Remedy: remove the date |
| Hidden text | Remedy: entity neutering. The text is masked and rewritten until a small model has missed the meeting three times in a row |
| Text and date, told to forget the future | Remedy: an instruction in the prompt |
| Card with <<forecast_card_fields|d>> fixed answers | Remedy: give the model features and no sentence |

Claude Opus 5.6 is the large model that reads. Claude Haiku 5.5 is the small model that checks the hidden texts, and it answers the question too. Claude Sonnet 5.6 rewrites the texts and fills the cards. All were asked in December 2026. Their vendor gives October 2026 as the end of the reliable knowledge of the large model and June 2026 for the small one. What a model must not know is the yield on the day on which the trade is closed. That day lies inside this time for all <<forecast_outcome_before_large_model|d>> meetings in the case of the large model, the last of them on <<forecast_last_outcome_day_of_its_month|d>> October 2026, and for <<forecast_outcome_before_small_model|d>> in the case of the small one. So the test has no meeting that the large model cannot know.

The question, the versions and the one test of significance were fixed before any answer was compared with the market. [`PROTOCOL.md`](PROTOCOL.md) is that text, byte for byte as it was frozen on 26 December 2026 (md5 `0716c369391310231b4a6d376e97fcb9`). It is the second version: the first one was written for the pilot. The history of this repository starts after the run, so it cannot show the date of the freeze.

The protocol has three questions. This folder holds the first one, the monthly question, with all its answers. Question 2, on the tone of a statement, belongs to a separate project, [fomc-llm-lookahead](https://github.com/tugsuz/fomc-llm-lookahead). Question 3 rests on a data file of another institution, and its numbers are not mine to show yet. `ask.py` and `score.py` are the scripts of the run without these two questions, so their checksums differ from the ones at the end of the protocol. For the monthly question `score.py` writes the same table as the frozen script, number for number.

## Results

Right direction in percent, as the mean of the hit rate on rises and the hit rate on falls. Always saying the same gives 50. In brackets: 90 percent interval from redrawing the statements.

| What the model saw | Large model | Small model |
|---|---|---|
| Text and date | <<forecast_right_opus_full|.0f>> [<<forecast_right_opus_full_low|.0f>>, <<forecast_right_opus_full_high|.0f>>] | <<forecast_right_haiku_full|.0f>> [<<forecast_right_haiku_full_low|.0f>>, <<forecast_right_haiku_full_high|.0f>>] |
| Only the date, no text | <<forecast_right_opus_date|.0f>> [<<forecast_right_opus_date_low|.0f>>, <<forecast_right_opus_date_high|.0f>>] | <<forecast_right_haiku_date|.0f>> [<<forecast_right_haiku_date_low|.0f>>, <<forecast_right_haiku_date_high|.0f>>] |
| Text without the date | <<forecast_right_opus_no_date|.0f>> [<<forecast_right_opus_no_date_low|.0f>>, <<forecast_right_opus_no_date_high|.0f>>] | <<forecast_right_haiku_no_date|.0f>> [<<forecast_right_haiku_no_date_low|.0f>>, <<forecast_right_haiku_no_date_high|.0f>>] |
| Hidden text | <<forecast_right_opus_neutered|.0f>> [<<forecast_right_opus_neutered_low|.0f>>, <<forecast_right_opus_neutered_high|.0f>>] | <<forecast_right_haiku_neutered|.0f>> [<<forecast_right_haiku_neutered_low|.0f>>, <<forecast_right_haiku_neutered_high|.0f>>] |
| Text and date, told to forget the future | <<forecast_right_opus_told|.0f>> [<<forecast_right_opus_told_low|.0f>>, <<forecast_right_opus_told_high|.0f>>] | <<forecast_right_haiku_told|.0f>> [<<forecast_right_haiku_told_low|.0f>>, <<forecast_right_haiku_told_high|.0f>>] |
| Card with <<forecast_card_fields|d>> fixed answers | <<forecast_right_opus_card|.0f>> [<<forecast_right_opus_card_low|.0f>>, <<forecast_right_opus_card_high|.0f>>] | <<forecast_right_haiku_card|.0f>> [<<forecast_right_haiku_card_low|.0f>>, <<forecast_right_haiku_card_high|.0f>>] |
| Best of <<forecast_rules_tried|.0f>> rules without a model | <<forecast_rule_best|.0f>> [<<forecast_rule_slope_low|.0f>>, <<forecast_rule_slope_high|.0f>>] | |

**The date is enough.** Both models do as well with the date alone as with the text and the date. For the large model the two inputs give another direction in <<forecast_text_differs_from_date|.0f>> of the <<forecast_statements|.0f>> cases. The usual backtest is wrong <<forecast_wrong_opus_full|.0f>> times, and never when the yield moved by <<forecast_large_move_bp|.0f>> basis points or more: it is right in all <<forecast_right_large_moves_opus_full|.0f>> such cases. The largest move that it got wrong is <<forecast_largest_move_wrong_opus_full|.1f>> basis points.

**Hidden texts take the forecast away from the model that checked.** The loop rewrote each text until the small model had missed the meeting by more than <<forecast_guess_window_days|d>> days three times in a row. One round was enough for <<forecast_rounds_one|.0f>> texts, and the longest loop took <<forecast_rounds_most|.0f>> rounds. The decision can still be read in <<forecast_decision_read|.0f>> of the <<forecast_statements|.0f>> hidden texts. With them the small model falls from <<forecast_right_haiku_full|.0f>> percent to <<forecast_right_haiku_neutered|.0f>>. With the card it stands at <<forecast_right_haiku_card|.0f>> too, so the fall can be lost memory or lost content. The rule of the loop is narrow: among its <<forecast_small_guesses|.0f>> last guesses the small model named the right year <<forecast_small_right_year_guesses|.0f>> times, for <<forecast_small_right_year_texts|.0f>> of the texts.

**They do not take it away from a stronger reader.** The large model guessed the date of each hidden text once. Every guess is the exact day of a scheduled meeting: the right one for <<forecast_exact_day|.0f>> texts, the meeting before or after for <<forecast_not_found_next_meeting|.0f>> (<<forecast_not_found_next_meeting_days_low|.0f>> to <<forecast_not_found_next_meeting_days_high|.0f>> days away), and a meeting further away for <<forecast_not_found_further|.0f>> (<<forecast_not_found_further_days_low|.0f>> to <<forecast_not_found_further_days_high|.0f>> days). The year is right for <<forecast_right_year|.0f>> texts. With the hidden texts the large model is right in <<forecast_right_opus_neutered|.0f>> percent.

**The one test of the protocol.** Is the large model, with hidden text, right more often than a reader who takes only the decision from it? When the yield moves are dealt out again among statements with the same decision, the model is right in <<forecast_shuffled_mean|.0f>> percent on average. <<forecast_shuffles_as_good|d>> of <<forecast_shuffles|,d>> such shuffles reach its <<forecast_right_opus_neutered|.0f>> percent. The shuffle takes out what the decision says. It does not take out what an honest reader could get from the tone, as the protocol says in its limits. So the shuffle alone cannot tell reading from memory. What points to memory is that the date alone, with no text, gives <<forecast_right_opus_date|.0f>> percent.

**Where the large model missed the meeting.** With these <<forecast_not_found|.0f>> texts it was right in <<forecast_hidden_right_count_not_found|.0f>>. That is too few for a conclusion.

**The card.** It holds <<forecast_card_fields|d>> fields with fixed answers, no sentence and no number. The large model is still right in <<forecast_right_opus_card|.0f>> percent with it, the small one in <<forecast_right_haiku_card|.0f>>. The large model was not asked to date the cards. So this test cannot say how much of that is reading and how much is memory.

**An order to forget.** Told to use only what was known on the release day, the large model is right in <<forecast_right_opus_told|.0f>> percent and says that it is <<forecast_sure_opus_told|.0f>> percent sure. With text and date it is right in <<forecast_right_opus_full|.0f>> percent and says <<forecast_sure_opus_full|.0f>>.

All numbers are in [`results.txt`](results.txt), which the protocol planned, and in [`checks.txt`](checks.txt), which it did not plan. `results.txt` also has what the protocol promised beyond the hit rates: the gain of each version in basis points, a Sharpe ratio, and the share of the gain that the date alone earns. I do not quote these. The trade has about eight meetings a year, no costs and no carry, and it could never have been made: it is a backtest of memory.

## Run it

```
python3 score.py --selftest      # made-up answers on the real yields: does the scoring find what is there?
python3 score.py                 # writes results.txt and results.csv from answers.csv
python3 checks.py                # writes checks.txt and checks.csv
python3 ask.py --selftest        # the asking script with a made-up model
```

These four commands need no key and no network, and they cost nothing. `score.py` and `checks.py` need numpy and pandas. The self-test of `score.py` also prints how often the test says yes for made-up models of a given hit rate. These are estimates from many made-up models, so they can differ from the numbers in the protocol by about a point.

`python3 ask.py` asks the models again. It needs a key for the API of their vendor in the variable `ANTHROPIC_API_KEY`, and it stops at a cost limit. All calls of this study cost <<forecast_cost_total|.2f>> dollars, the run with the date alone <<forecast_cost_date_alone_cents|.0f>> cents ([`cost.csv`](cost.csv)). A new run gives other texts and other answers, because a model does not answer the same way twice.

## Files

| File | What it is |
|---|---|
| `PROTOCOL.md` | The rules, as frozen before any answer was compared with the market. The file is not changed for this repository |
| `ask.py` | Hides the texts, fills the cards and asks the models. It opens no market data |
| `score.py` | Turns the answers into the tables of the protocol |
| `checks.py` | More checks on the same answers, all exploratory |
| `sample.csv` | The <<forecast_all_statements|d>> dates with the decision of each meeting, and which ones are pilot statements |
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
