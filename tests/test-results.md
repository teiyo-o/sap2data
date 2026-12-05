# Tests and the blind test

Run these commands from the project root after building the image with `docker build -t sap2data .`. The scripts use one CPU by default.

The rules were made with made-up documents only, with known answers: `tests/samples/` and `tests/generators/generate_synthetic.py` for usual layouts, and
`tests/generators/generate_hard.py` for more than 100 difficult tricks, such as two-line headings, prices per 100, no headings, copies, rotated pages or misleading names.
`tests/generators/generate_pictures.py` makes bills that are only a picture, with a table of taxes or with several discounts per line, and photos of bills that lie on a table.
`tests/generators/generate_templates.py` makes bills in 18 layouts, such as those that people download as a template, and `tests/generators/generate_any.py` puts a new layout together at random for every bill. To make new ones:

```bash
tools/dev/hard.sh hard --first 1 --count 50 --mix 4
```

To score the program on your own bills, place them in `tests/pdfs/`, check them on the page and copy the saved JSON files into `tests/output/`. It prints counts only:

```bash
tools/dev/py.sh -m tests.scoring.score_checked tests/pdfs tests/output
```

`tests/pdfs/` holds real documents. It is not in git, not in the image and not used by any test.

```bash
tools/dev/test.sh
tools/dev/py.sh -m tests.scoring.eval_holdout
```

The first time that new made-up PDFs were read (rules only): of 3,840 digital ones with 2 to 5 tricks each, 3,825 were exactly right, 12 were not `VALID`, 2 were `VALID` with
a wrong text, and 1 had a mistake in its own answers. Of 120 scans with 2 tricks each, 95 were right, 21 were not `VALID`, and 4 were `VALID` with something wrong or missing.
Of 1,920 later ones with 3 or 4 tricks each, also from small shops, 1,916 were right, 2 were not `VALID`, and 2 were `VALID` with a wrong text.
Of 3,600 more with 4 tricks each, 3,588 were right, 8 were not `VALID`, 3 were `VALID` with something wrong or missing, and 1 could not be read.
With today's OCR model, four times 200 new scans (half French, half English; clean, crooked, faded, blurred or photographed): 690 of 800 were right, 105 were not `VALID`, and 5 were `VALID`
with something wrong or missing (2, 2, 1 and 0 in the four batches, because the causes were fixed after each). Of 120 new bills that are only a picture, 110 were right and 10 were not `VALID`.
Since photos can be opened directly, all of them read for the first time:

| New made-up documents | Number | Right | Not `VALID` | `VALID` with something wrong or missing |
|---|---|---|---|---|
| Digital PDFs with 4 tricks | 1,200 | 1,194 | 5 | 1 |
| Scans with 200 DPI | 400 | 341 | 55 | 4 |
| Scans with 400 DPI | 220 | 192 | 24 | 4 |
| Photos of a phone | 234 | 219 | 15 | 0 |
| Small photos, 1,600 pixels | 234 | 198 | 35 | 1 |

The causes of the wrong ones are fixed, but the next new PDFs can bring others, and so can real documents.

Then came layouts instead of tricks. First four that people download as a template and fill in, with six sets of words. A set was read for the first time only after the sets before it were fixed:

| Words of the four templates, digital | Number | Right | Not `VALID` | `VALID` with something wrong or missing | After fixing the causes: right / not `VALID` / wrong |
|---|---|---|---|---|---|
| Second set | 400 | 288 | 80 | 32 | 400 / 0 / 0 |
| Third set, unusual words | 400 | 170 | 192 | 38 | 394 / 6 / 0 |
| Fourth set, unusual words | 400 | 196 | 190 | 14 | 373 / 27 / 0 |
| Fifth set, words from template websites | 400 | 331 | 30 | 39 | 400 / 0 / 0 |
| Sixth set, words from other websites | 400 | 229 | 170 | 1 | 400 / 0 / 0 |

Fourteen more layouts, each read for the first time before anything was fixed for it: of 1,620 digital bills, 1,065 were right, 304 were not `VALID`, and 251 were `VALID` with something wrong or missing, nearly all in three layouts (two tables, sections with titles, two pages). After fixing the causes, 980 bills of these layouts were all right.

At last, layouts put together at random, so that no two bills look the same. The harder half has the tax inside of the prices, totals side by side, only names and amounts, or headings on two lines. This is the best guess of how the program does on a layout that it has never seen:

| Layouts at random, read for the first time, in this order | Number | Right | Not `VALID` | `VALID` with something wrong or missing |
|---|---|---|---|---|
| Digital | 1,000 | 893 | 90 | 17 |
| Digital, after fixing those | 1,000 | 902 | 98 | 0 |
| Digital, harder | 1,000 | 854 | 117 | 29 |
| Digital, harder, after fixing those | 1,500 | 1,340 | 160 | 0 |
| Scans and photos | 180 | 125 | 50 | 5 |
| Scans and photos, harder, eight batches, causes fixed after each | 3,000 | 2,098 | 871 | 31 |
| The last of these batches alone | 780 | 542 | 232 | 6 |

Most of the digital ones that are not `VALID` have only a "Reference no.", which the program does not take for the number of the bill.
So of new scans and photos, about 7 in 10 are right, nearly 3 in 10 ask for a look, and about 1 in 100 is `VALID` with a mistake. Mostly it is in the name of an item, such as a missing line or letter. Three times in the last batch it was one unit price, and once a net total was left out; the causes of those are fixed. **Compare every bill with its original before you book it**, above all scans.
All of these are made-up bills. How the program does on real ones of your own is not known: `score_checked` tells.

`eval_holdout` prints totals only, no names. If you fix a rule because of a file in `tests/pdfs/`, that file is no longer a blind test. This has happened to the first 62 files: they were opened to find
out what goes wrong, so an honest score needs new ones.

Peak memory, measured by `tests/test_memory.py`: 73 MB for digital PDFs, 395 MB for scans, 1,342 MB with the language model. A photo takes 2 to 4 seconds on a computer with 12 processors that has nothing else to do, and about 11 if the language model is asked, too.
