#!/usr/bin/env python3
"""Build the single-file study site from raw_questions.json + assets/."""
import json, re, os, base64, html
from collections import defaultdict

RAW = json.load(open('raw_questions.json'))

CHAPTERS = [
    'Management Information', 'Materials', 'Managing Inventory', 'Labour', 'Overheads',
    'Absorption and Marginal Costing', 'Process Costing, Joint Products and Further Processing',
    'Cost Classification', 'Job, Batch and Service Costing', 'Alternative Cost Accounting Methods',
    'Sampling Techniques and Expected Values', 'Forecasting Costs and Revenues',
    'Time Series Analysis', 'Index Numbers', 'Spreadsheets', 'Compounding and Discounting',
    'Investment Appraisal', 'Nature and Purpose of Budgeting',
    'Fixed and Flexible Budgets, Budgetary Control, and Reporting',
    'Behavioural Aspects of Budgeting', 'Presenting Information', 'Summarising and Analysing Data',
    'Standard Costing and Variance Analysis', 'Introduction to Performance Management',
    'Analysing Performance', 'Monitoring Performance, Cost Reductions, and Value Enhancement',
]

OPT = re.compile(r'^([A-D])[\.\)]\s*(.*)$')
ITEM = re.compile(r'^\(?(\d{1,2})[\.\)]\s*(.*)$')

def esc(t):
    return html.escape(t, quote=False)

def join_lines(lines):
    """Merge hard-wrapped PDF lines into paragraphs."""
    paras, cur = [], []
    for ln in lines:
        t = ln.strip()
        if not t:
            continue
        if cur:
            prev = cur[-1]
            if re.search(r'[\.\:\?\!]$', prev) and re.match(r'[A-Z0-9“"(]', t):
                paras.append(cur)
                cur = [t]
            else:
                cur.append(t)
        else:
            cur = [t]
    if cur:
        paras.append(cur)
    out = []
    for p in paras:
        s = ' '.join(p)
        s = re.sub(r'\s+', ' ', s).strip()
        s = re.sub(r'\s+([,.;:])', r'\1', s)
        out.append(s)
    return out

# Question content overrides. Questions whose blocks cannot be faithfully
# rendered from the extracted crops/js blocks get a hand-written HTML body
# here, keyed by (chapter_index, question_number). The override body is
# inserted in place of the auto-built body and is NOT passed through inner()
# (so it may contain raw HTML, real tables, green highlights etc.).
#
# Chapter indices are 0-based (chapter 1 = index 0), matching raw_questions.json.
Q_OVERRIDE = {
    (6, 10): '''
<p style="margin-bottom:10px">Two products P and Q are created from a joint process. Both products can be sold
immediately after split-off. There are no opening inventories and no work in
progress. The following data are available for last period:</p>
<table class="fixed-table">
  <tr><th style="text-align:left">&nbsp;</th><th>$</th></tr>
  <tr><td>Total joint production costs</td><td>77,800</td></tr>
</table>
<table class="fixed-table" style="margin-top:8px">
  <tr>
    <th style="text-align:left">Product</th>
    <th>Production units</th>
    <th>Sales units</th>
    <th>Selling price per unit</th>
  </tr>
  <tr><td style="text-align:left">P</td><td>12,000</td><td>10,000</td><td>$10</td></tr>
  <tr><td style="text-align:left">Q</td><td>10,000</td><td>8,000</td><td>$12</td></tr>
</table>
''',
    (9, 8): '''
<p style="margin-bottom:10px">8. Which of the statements relate to traditional absorption costing and which to activity-based costing?</p>
<table class="fixed-table abac-table">
  <tr>
    <th>Statement</th>
    <th>Traditional Absorption</th>
    <th>Activity based</th>
  </tr>
  <tr>
    <td>Overheads are allocated to cost pools</td>
    <td class="green-cell">&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td>Recognises the diversity and complexity of operations</td>
    <td>&nbsp;</td>
    <td class="green-cell">&nbsp;</td>
  </tr>
  <tr>
    <td>Tends to apportion a greater share of overheads to high volume products</td>
    <td class="green-cell">&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td>Uses both volume related and transaction based cost drivers</td>
    <td>&nbsp;</td>
    <td class="green-cell">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 18 (index 17) — cash budget items
    (17, 15): '''
<p style="margin-bottom:10px">Which of the following items would <b>not</b> normally be included in a cash budget?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Depreciation</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Allowances for irrecoverable debts</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Profit on sale of equipment</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">None of them</span></div>
''',
    (17, 16): '''
<p style="margin-bottom:10px">Which of the following <b>is</b> a cash item?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Repayment of loan notes</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Depreciation of machine tools</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Allowances for irrecoverable debts</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Profit on sale of a non-current asset</span></div>
''',
    # Chapter 22 (index 21) question 9 — True/False table replacing stray figure crops
    (21, 9): '''
<p style="margin-bottom:10px">Indicate whether each of the following statements is true or false.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Primary data is usually less expensive to produce than secondary data because it is available from within the organisation.</td>
    <td>&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. All data can be classified as either discrete or continuous.</td>
    <td>&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 22 (index 21) question 10 — expected value table + options (reformatted from PDF literal text); ans CD
    (21, 10): '''
<p style="margin-bottom:10px">A project will cost $11.5 million. The forecasted revenue arising for two possible economic conditions are shown in the table below:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Economic condition</th>
    <th>Probability (p)</th>
    <th>Revenue (r) $ million</th>
    <th>(p &times; r) $ million</th>
  </tr>
  <tr>
    <td style="text-align:left">Adverse</td>
    <td>0.3</td>
    <td>8</td>
    <td>2.4</td>
  </tr>
  <tr>
    <td style="text-align:left">Favourable</td>
    <td>0.7</td>
    <td>15</td>
    <td>10.5</td>
  </tr>
  <tr>
    <td style="text-align:left"><b>Expected value</b></td>
    <td></td>
    <td></td>
    <td><b>12.9</b></td>
  </tr>
</table>
<p style="margin-bottom:10px">10. Which TWO of the following statements are CORRECT?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">The forecast suggests that the project will make a profit of $1.4 million</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">The forecast suggests that the project could make a loss of $9.1 million</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">The forecast suggests that the project could make a loss of $3.5 million</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">If the two economic outcomes were forecast as being equally likely, the expected revenue would match the cost</span></div>
''',
    # Chapter 23 (index 22) question 22 — variance identification, clickable A/B/C/D
    (22, 22): '''
<p style="margin-bottom:10px">A company has a favourable direct labour efficiency variance. What could have caused this?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Adverse fixed overhead capacity variance</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Favourable fixed overhead efficiency variance</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Adverse direct labour efficiency variance</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Favourable direct labour rate variance</span></div>
''',
    # Chapter 25 (index 24) question 7 — effects table (no answer key, no green cells)
    (24, 7): '''
<p style="margin-bottom:10px">An increase in the current ratio could be caused by which of the following?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Ratio</th>
    <th>Increase</th>
    <th>Decrease</th>
  </tr>
  <tr>
    <td style="text-align:left">Current ratio</td>
    <td>&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Acid test ratio</td>
    <td>&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 25 (index 24) question 8 — ROCE; drop stray worked-answer text and Q7 data table
    (24, 8): '''
<p style="margin-bottom:10px">Which of the following measures is best for measuring the efficiency of a retailer?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Gross profit</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Return on capital employed</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Turnover per square metre of shop floor space</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Asset turnover</span></div>
''',
    # Chapter 25 (index 24) question 1: efficiency & capacity ratios; ans A
    (24, 1): '''
<p style="margin-bottom:10px">The budget for a call centre expects workers to work a total of 2,400 hours in a period and for each worker to answer 10 customer enquiries per hour. 2,300 hours were actually worked and 25,000 customer enquiries were answered.</p>
<p style="margin-bottom:10px">1. What are the efficiency and capacity ratios for the period?</p>
<table class="fixed-table">
  <tr>
    <th>&nbsp;</th>
    <th>Efficiency ratio</th>
    <th>Capacity ratio</th>
  </tr>
  <tr>
    <td class="opt" data-k="A">A.</td>
    <td>109%</td>
    <td>96%</td>
  </tr>
  <tr>
    <td class="opt" data-k="B">B.</td>
    <td>96%</td>
    <td>109%</td>
  </tr>
  <tr>
    <td class="opt" data-k="C">C.</td>
    <td>96%</td>
    <td>104%</td>
  </tr>
  <tr>
    <td class="opt" data-k="D">D.</td>
    <td>109%</td>
    <td>104%</td>
  </tr>
</table>
''',
    # Chapter 25 (index 24) question 2: current ratio / acid test ratio effect; ans D
    (24, 2): '''
<p style="margin-bottom:10px">A firm with current assets of $40 million and current liabilities of $20 million buys $5 million of inventory on credit which increases its inventory level to $10 million.</p>
<p style="margin-bottom:10px">2. What will the effect be on its current ratio and acid test (quick) ratio?</p>
<table class="fixed-table">
  <tr>
    <th>&nbsp;</th>
    <th>Current ratio</th>
    <th>Acid test ratio</th>
  </tr>
  <tr>
    <td class="opt" data-k="A">A.</td>
    <td>Increase by 25%</td>
    <td>Unchanged</td>
  </tr>
  <tr>
    <td class="opt" data-k="B">B.</td>
    <td>Reduce by 10%</td>
    <td>Unchanged</td>
  </tr>
  <tr>
    <td class="opt" data-k="C">C.</td>
    <td>Increase by 25%</td>
    <td>Reduce by 20%</td>
  </tr>
  <tr>
    <td class="opt" data-k="D">D.</td>
    <td>Reduce by 10%</td>
    <td>Reduce by 20%</td>
  </tr>
</table>
''',
    # Chapter 6 (index 5) question 11 — absorption vs marginal table with green cells, includes Q12 preamble
    (5, 11): '''
<p style="margin-bottom:10px">Production 14,000 units; Fixed production costs $63,000; Sales 12,000 units; Fixed selling costs $12,000; Normal activity 14,000 units; Absorption costing profit $36,000.</p>
<p style="margin-bottom:10px">Which costing method is most suited to each of the following statements?</p>
<table class="fixed-table abac-table">
  <tr>
    <th>Statement</th>
    <th>Absorption Costing</th>
    <th>Marginal Costing</th>
  </tr>
  <tr>
    <td>It is easy to use</td>
    <td>&nbsp;</td>
    <td class="green-cell">&nbsp;</td>
  </tr>
  <tr>
    <td>It is useful for decision making</td>
    <td>&nbsp;</td>
    <td class="green-cell">&nbsp;</td>
  </tr>
  <tr>
    <td>It values inventory in line with International Accounting Standards</td>
    <td class="green-cell">&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td>It assists in controlling overhead costs</td>
    <td class="green-cell">&nbsp;</td>
    <td>&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 6 (index 5) question 12 — marginal costing profit working + retained statements; answer $27000
    (5, 12): '''
<p style="margin-bottom:10px">Using the data in the previous question, what is the profit under marginal costing?</p>
<table class="fixed-table">
  <tr><th style="text-align:left">&nbsp;</th><th>$</th></tr>
  <tr><td>Absorption costing profit</td><td>36,000</td></tr>
  <tr><td>Less: rise in inventory &times; fixed production overhead per unit (2,000 &times; $4.50 (W))</td><td>(9,000)</td></tr>
  <tr><td><b>Marginal costing profit</b></td><td><b>27,000</b></td></tr>
</table>
<p style="margin-bottom:10px">Which of the following statements is correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">It is easy to use</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">It is useful for decision making</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">It values inventory in line with International Accounting Standards</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">It assists in controlling overhead costs</span></div>
''',
    # Chapter 5 (index 4) question 9 — blanket absorption rate; literal T-account table; ans A
    (4, 9): '''
<p style="margin-bottom:10px">A company uses a blanket overhead absorption rate of $5 per direct labour hour.</p>
<p style="margin-bottom:10px">Actual overhead expenditure in a period was as budgeted.</p>
<p style="margin-bottom:10px">The under/over absorbed overhead account for the period has the following entries:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Debit $</th>
    <th>Credit $</th>
  </tr>
  <tr>
    <td style="text-align:left">Production overhead</td>
    <td>4,000</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Statement of profit or loss</td>
    <td>&nbsp;</td>
    <td>4,000</td>
  </tr>
  <tr>
    <td style="text-align:left"><b>Total</b></td>
    <td><b>4,000</b></td>
    <td><b>4,000</b></td>
  </tr>
</table>
<p style="margin-bottom:10px">9. Which of the following statements is TRUE?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Actual direct labour hours were 800 less than budgeted</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Actual direct labour hours were 800 more than budgeted</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Actual direct labour hours were 4,000 less than budgeted</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Production overhead was over absorbed by $4,000</span></div>
''',
    # Chapter 17 (index 16) question 15 — asset expenditure; TWO correct (A and C); ans AC
    (16, 15): '''
<p style="margin-bottom:10px">15. Which TWO of the following statements relating to asset expenditure are correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">The cost of purchasing or improving non-current assets is classified as asset expenditure</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Asset expenditure appears as expenditure in an organisation's statement of profit or loss</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Asset expenditure increases the value of assets in an organisation's statement of financial position</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Asset expenditure includes purchasing inventory</span></div>
''',
    # Chapter 17 (index 16) question 16 — IRR calculation; ans C (12.5%)
    (16, 16): '''
<p style="margin-bottom:10px">Using an interest rate of 10% per year the net present value (NPV) of a project has been correctly calculated as $50. If the interest rate is increased by 1% the NPV of the project falls by $20.</p>
<p style="margin-bottom:10px">16. What is the internal rate of return (IRR) of the project?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">7·5%</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">11·7%</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">12·5%</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">20·0%</span></div>
''',
}

ANS_OVERRIDE = {
    (24, 1): 'A',
}

def q_override_body(ch_idx, num):
    """Return a hand-written HTML body for a question, or None."""
    return Q_OVERRIDE.get((ch_idx, num))

# Stray crops that are not part of a question: these are formula fragments from
# the worked examples printed above the question number.
DROP_FIGS = {
    '3e89525e159ce186.png',   # chapter 3 question 2
    '4b3b8c9212f5047d.png',   # chapter 3 question 9
    'f612c46170c11675.png',   # chapter 3 question 12
    '014ed7aa865104b1.png',   # chapter 3 question 12
    '832f557da307c0b4.png',   # chapter 22 question 2: CV formula sigma/mu stray
    '746750fac282e3e2.png',   # chapter 22 question 5: "$2,788" stray
    '88ab59ac536745ab.png',   # chapter 22 question 8: "1,525-1,000" stray
    '7c4d838eaa9b6c9b.png',   # chapter 22 question 9: green-highlighted statement (replaced by Q_OVERRIDE)
    '6a5f5184acc6e809.png',   # chapter 26 question 17: value-analysis stray
    '7ee29410e0b43d17.png',   # chapter 5 question 9: labour-hours budget stray
    'b11af79468fcb825.png',   # chapter 5 question 12: "180,000" stray
    '0fc5cfdb6e069ab2.png',   # chapter 5 question 13: "360,000" stray
    '9de8cc55561c94e0.png',   # chapter 5 question 12: labour rate table stray (duplicate of Q9 labour budget)
    'ae526db2997e9c29.png',   # chapter 5 question 9: T-account image replaced by Q_OVERRIDE literal table
    '737d6597da61542d.png',   # chapter 22 question 10: True/False statement stray ("All data can be classified as either discrete or continuous")
    '52e438a3c631905a.png',   # chapter 22 question 5: CV formula stray (coefficient of variation = std dev / mean)
}

def build_blocks(q):
    blocks = q['blocks']
    title = None
    chunks = []          # ('p', text) ('opt', label, text) ('item', num, text) ('fig', src)
    cur = None
    just_title = False

    def flush():
        nonlocal cur
        if not cur:
            return
        if cur['type'] == 'p':
            for s in join_lines(cur['lines']):
                chunks.append(('p', s))
        else:
            text = ' '.join(cur['lines'])
            text = re.sub(r'\s+', ' ', text).strip()
            chunks.append((cur['type'], cur['label'], text))
        cur = None

    for b in blocks:
        if b['t'] == 'fig':
            flush()
            if b.get('src') in DROP_FIGS:
                continue
            chunks.append(('fig', b['src'], b.get('cls', 'fig'), b.get('w', 0)))
            continue
        txt = b['text'].strip()
        x = b['x']
        if b.get('first') and title is None:
            flush()
            m = re.match(r'^(\d{1,3})[\.\)]\s*(.*)$', txt)
            title = m.group(2) if m else txt
            just_title = True
            continue
        # continuation of a two-line bold question heading
        if just_title and b.get('bold') and x < 100 and not OPT.match(txt):
            title = (title + ' ' + txt).strip()
            just_title = False
            continue
        just_title = False
        m = OPT.match(txt)
        if m and x < 105:
            flush()
            cur = {'type': 'opt', 'label': m.group(1), 'x': x, 'lines': [m.group(2)]}
            continue
        m = ITEM.match(txt)
        if m and 70 < x < 105:
            flush()
            cur = {'type': 'item', 'label': m.group(1), 'x': x, 'lines': [m.group(2)]}
            continue
        if cur and cur['type'] in ('opt', 'item') and x > cur['x'] + 6:
            cur['lines'].append(txt)
        elif cur and cur['type'] == 'p':
            cur['lines'].append(txt)
        else:
            flush()
            cur = {'type': 'p', 'label': None, 'x': x, 'lines': [txt]}
    flush()
    return title, chunks

def inner(chunks):
    parts = []
    items = 0
    for c in chunks:
        if c[0] == 'p':
            parts.append(f'<p>{esc(c[1])}</p>')
        elif c[0] == 'opt':
            parts.append(
                f'<div class="opt" data-k="{esc(c[1])}">'
                f'<span class="opt-k">{esc(c[1])}</span>'
                f'<span class="opt-v">{esc(c[2])}</span></div>')
        elif c[0] == 'item':
            parts.append(
                f'<div class="numitem"><span class="numitem-k">{esc(c[1])}</span>'
                f'<span>{esc(c[2])}</span></div>')
        elif c[0] == 'fig':
            cls = c[2]
            w = c[3] if len(c) > 3 else 0
            maxw = max(240, min(640, round(w * 2.0))) if w else 620
            parts.append(
                f'<figure class="fig fig-{esc(cls)}" style="max-width:{maxw}px">'
                f'<img data-src="{esc(c[1])}" alt="Question table or diagram"></figure>')
    return '\n'.join(parts)

# ------------------------------------------------------------------ assemble
by_chapter = defaultdict(list)
for q in RAW:
    by_chapter[q['chapter']].append(q)

# Some tables run over a page break, so the crop for the last row lands above the
# next question's number and gets picked up as that question's first block. Move
# those trailing rows back to the question they belong to.
CONTINUATION_FIGS = {
    '445e1143f6b14ad2.png',   # last row of chapter 24 question 11's table
    '15ce480fdd6f0436.png',   # last row of chapter 24 question 12's table
}

def move_continuations(qs):
    for i in range(1, len(qs)):
        blocks = qs[i]['blocks']
        while blocks and blocks[0]['t'] == 'fig' \
                and blocks[0].get('src') in CONTINUATION_FIGS:
            qs[i - 1]['blocks'].append(blocks.pop(0))

ANSWERS = {}
if os.path.exists('answers.json'):
    ANSWERS = {int(k): {x['num']: x['a'] for x in v if x['a']}
               for k, v in json.load(open('answers.json')).items()}

chapters = []
for ci, name in enumerate(CHAPTERS):
    qs = sorted(by_chapter.get(ci, []), key=lambda q: q['page'])
    move_continuations(qs)
    items = []
    for q in qs:
        title, chunks = build_blocks(q)
        if not title:
            first_p = next((c[1] for c in chunks if c[0] == 'p'), '')
            title = (first_p[:150] + '…') if len(first_p) > 150 else first_p
            if first_p:
                chunks = list(chunks)
                try:
                    chunks.remove(('p', first_p))
                except ValueError:
                    pass
        ov = q_override_body(ci, q['num'])
        body = ov if ov is not None else inner(chunks)
        ans = ANSWERS.get(ci, {}).get(q['num'], '')
        ans = ANS_OVERRIDE.get((ci, q['num']), ans)
        labels = set(re.findall(r'data-k="([A-D])"', body))
        pick = bool(re.fullmatch(r'[A-D]+', ans or '')) and bool(labels) \
            and set(ans).issubset(labels)
        items.append({
            'num': q['num'],
            'page': q['page'],
            'title': title or '',
            'body': body,
            'empty': not chunks,
            'hasfig': any(c[0] == 'fig' for c in chunks),
            'ans': ans,
            'pick': pick,
        })
    chapters.append({'n': ci + 1, 'title': name, 'items': items})

total = sum(len(c['items']) for c in chapters)
empty = sum(1 for c in chapters for it in c['items'] if it['empty'])
noimg = [it for c in chapters for it in c['items'] if not it['hasfig'] and not it['body']]
interactive = sum(1 for c in chapters for it in c['items'] if it['pick'])
print('chapters', len(chapters), 'questions', total, 'empty', empty,
      'interactive', interactive)

# image map (only the crops the page actually references)
used_srcs = set()
for ch in chapters:
    for it in ch['items']:
        for m in re.finditer(r'data-src="([^"]+)"', it['body']):
            used_srcs.add(m.group(1))

data_uris = {}
for f in os.listdir('assets'):
    if f.endswith('.png') and f in used_srcs:
        with open(os.path.join('assets', f), 'rb') as fh:
            data_uris[f] = 'data:image/png;base64,' + base64.b64encode(fh.read()).decode()

# ------------------------------------------------------------------ template
CSS = r'''
:root{
  --red:#e01b2e; --red-2:#ff3347; --ink:#0a0a0b; --ink-2:#151517;
  --paper:#ffffff; --muted:#6b6b72; --line:#e8e8ec;
  --max:820px; --ease:cubic-bezier(.22,.61,.36,1);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;color:#e8e8ee;
  background:
    radial-gradient(900px 520px at 6% -10%,rgba(224,27,46,.10),transparent 62%),
    radial-gradient(760px 540px at 102% 2%,rgba(255,80,120,.07),transparent 60%),
    radial-gradient(760px 640px at 44% 108%,rgba(96,124,255,.05),transparent 62%),
    #000;
  background-attachment:fixed;
  font-family:'Roboto',system-ui,-apple-system,'Segoe UI',sans-serif;
  -webkit-font-smoothing:antialiased;font-size:16px;line-height:1.62}
a{color:inherit;text-decoration:none}
img{max-width:100%;display:block}

/* ---------- home ---------- */
.home{position:relative;min-height:100vh;background:var(--ink);color:#f4f4f5;overflow:hidden}
.aura{position:absolute;inset:-20%;pointer-events:none;filter:blur(10px)}
.aura span{position:absolute;display:block;border-radius:50%;filter:blur(90px);opacity:.55;
  animation:drift 26s var(--ease) infinite alternate}
.aura span:nth-child(1){width:52vw;height:52vw;background:#7a0a17;top:-12%;left:-8%}
.aura span:nth-child(2){width:38vw;height:38vw;background:#30040a;top:30%;right:-10%;animation-delay:-8s}
.aura span:nth-child(3){width:30vw;height:30vw;background:#b3102a;bottom:-18%;left:28%;opacity:.32;animation-delay:-15s}
@keyframes drift{from{transform:translate3d(0,0,0) scale(1)}
  to{transform:translate3d(4%,6%,0) scale(1.12)}}
.grain{position:absolute;inset:0;pointer-events:none;opacity:.16;
  background-image:radial-gradient(rgba(255,255,255,.14) 1px,transparent 1px);
  background-size:3px 3px;mix-blend-mode:overlay}

.wrap{position:relative;z-index:2;max-width:1080px;margin:0 auto;padding:0 24px}

.hero{padding:96px 0 40px;display:flex;flex-direction:column;gap:26px}
.kicker{display:inline-flex;align-items:center;gap:10px;font-size:12px;letter-spacing:.24em;
  text-transform:uppercase;color:#f0a7ad;font-weight:500}
.kicker::before{content:"";width:28px;height:1px;background:var(--red)}
.hero h1{margin:0;font-weight:700;letter-spacing:-.03em;line-height:.98;
  font-size:clamp(46px,8.4vw,104px)}
.hero h1 .out{color:transparent;-webkit-text-stroke:1.5px rgba(255,255,255,.45)}
.hero h1 em{font-style:normal;color:var(--red-2)}
.hero .sub{max-width:560px;color:#b9b9c0;font-size:17px;line-height:1.65;margin:0}
.credit{display:flex;align-items:center;gap:14px;margin-top:4px;flex-wrap:wrap}
.credit .label{font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:#8b8b93}
.credit .name{font-size:clamp(22px,3.4vw,34px);font-weight:700;letter-spacing:.06em;
  color:#fff}
.credit .name b{color:var(--red-2);font-weight:700}
.cta{display:flex;gap:12px;flex-wrap:wrap;margin-top:6px}
.btn{display:inline-flex;align-items:center;gap:10px;padding:14px 22px;border-radius:999px;
  font-size:14px;font-weight:500;letter-spacing:.01em;border:1px solid transparent;
  transition:transform .35s var(--ease),background .35s var(--ease),border-color .35s var(--ease),
    box-shadow .35s var(--ease),color .35s var(--ease)}
.btn svg{width:16px;height:16px;flex:none}
.btn-primary{background:var(--red);color:#fff;box-shadow:0 12px 40px -14px rgba(224,27,46,.9)}
.btn-primary:hover{background:var(--red-2);transform:translateY(-2px)}
.btn-ghost{border-color:rgba(255,255,255,.18);color:#ececf0;background:rgba(255,255,255,.02)}
.btn-ghost:hover{border-color:rgba(255,255,255,.4);transform:translateY(-2px)}

.chapters{padding:36px 0 90px}
.chapters-head{display:flex;align-items:baseline;justify-content:space-between;gap:20px;
  border-top:1px solid rgba(255,255,255,.12);padding-top:28px;margin-bottom:22px}
.chapters-head h2{margin:0;font-size:13px;letter-spacing:.22em;text-transform:uppercase;
  color:#9a9aa2;font-weight:500}
.chapters-head .count{font-size:13px;color:#6f6f78}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
.card{position:relative;display:flex;flex-direction:column;gap:12px;padding:20px;
  min-height:150px;
  border:1px solid rgba(255,255,255,.1);border-radius:16px;background:
    linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.012));
  transition:transform .4s var(--ease),border-color .4s var(--ease),background .4s var(--ease)}
.card::after{content:"";position:absolute;inset:0;border-radius:16px;pointer-events:none;
  background:radial-gradient(120px 80px at 100% 0,rgba(224,27,46,.35),transparent 70%);
  opacity:0;transition:opacity .4s var(--ease)}
.card:hover{transform:translateY(-4px);border-color:rgba(224,27,46,.55)}
.card:hover::after{opacity:1}
.card .top{display:flex;align-items:center;justify-content:space-between}
.card .no{font-size:12px;font-weight:700;letter-spacing:.16em;color:var(--red-2)}
.card .qn{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:#77777f}
.card h3{margin:0;font-size:16px;font-weight:500;line-height:1.4;letter-spacing:-.01em;
  color:#f0f0f2}
.card .arrow{margin-top:auto;display:flex;align-items:center;gap:8px;font-size:11px;
  letter-spacing:.12em;text-transform:uppercase;color:#8a8a92;
  transition:color .35s var(--ease),gap .35s var(--ease)}
.card .arrow svg{width:13px;height:13px;flex:none}
.card:hover .arrow{color:#fff;gap:12px}

footer.site{padding:30px 0 42px;border-top:1px solid rgba(255,255,255,.1);
  display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;
  font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:#71717a}
footer.site b{color:#e6e6ea;letter-spacing:.2em}

/* ---------- chapter pages ---------- */
.page{display:none;background:transparent}
.page.active{display:block}
.bar{position:sticky;top:0;z-index:20;
  background:rgba(0,0,0,.66);backdrop-filter:blur(26px) saturate(160%);
  -webkit-backdrop-filter:blur(26px) saturate(160%);
  border-bottom:1px solid rgba(255,255,255,.08);
  box-shadow:0 14px 32px -30px #000}
.bar-in{max-width:var(--max);margin:0 auto;padding:14px 24px;display:flex;align-items:center;
  justify-content:space-between;gap:16px}
.back{display:inline-flex;align-items:center;gap:8px;font-size:12px;letter-spacing:.14em;
  text-transform:uppercase;color:#b6b6be;transition:color .3s var(--ease),gap .3s var(--ease)}
.back:hover{color:var(--red);gap:11px}
.back svg{width:14px;height:14px}
.bar .meta{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#77777f}

.chapter{max-width:var(--max);margin:0 auto;padding:36px 24px 90px}
.chapter header{position:relative;overflow:hidden;border:1px solid rgba(255,255,255,.1);
  border-radius:26px;padding:26px 28px;margin-bottom:16px;
  background:linear-gradient(180deg,rgba(255,255,255,.055),rgba(255,255,255,.015));
  backdrop-filter:blur(26px) saturate(160%);
  -webkit-backdrop-filter:blur(26px) saturate(160%);
  box-shadow:0 1px 0 rgba(255,255,255,.08) inset,0 26px 56px -40px #000}
.chapter .no{font-size:12px;font-weight:700;letter-spacing:.2em;color:var(--red);
  text-transform:uppercase}
.chapter h1{margin:12px 0 0;font-size:clamp(28px,4.6vw,42px);line-height:1.12;
  letter-spacing:-.025em;font-weight:700;color:#fff}
.chapter .lede{margin:14px 0 0;color:#8b8b94;font-size:14px}

.q{padding:24px 26px;margin-bottom:12px;border:1px solid rgba(255,255,255,.09);
  border-radius:22px;
  background:linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.012));
  backdrop-filter:blur(24px) saturate(160%);
  -webkit-backdrop-filter:blur(24px) saturate(160%);
  box-shadow:0 1px 0 rgba(255,255,255,.06) inset,0 20px 44px -36px #000;
  transition:background .4s var(--ease),box-shadow .4s var(--ease),transform .4s var(--ease)}
.q:hover{background:linear-gradient(180deg,rgba(255,255,255,.07),rgba(255,255,255,.025));
  transform:translateY(-2px);
  box-shadow:0 1px 0 rgba(255,255,255,.09) inset,0 26px 48px -32px #000}
.q:last-child,.q:last-of-type{margin-bottom:0}
.q-head{display:flex;gap:16px;align-items:baseline}
.q-no{flex:none;font-size:13px;font-weight:700;letter-spacing:.08em;color:var(--red);
  padding-top:3px;min-width:32px}
.q-title{margin:0;font-size:17.5px;line-height:1.5;font-weight:500;letter-spacing:-.005em;
  color:#f2f2f5}
.q-body{margin-top:14px;padding-left:48px}
.q-body p{margin:0 0 12px;color:#cfcfd7}
.q-body p:last-child{margin-bottom:0}

/* fixed (hand-written) tables for overridden questions */
.fixed-table{width:100%;border-collapse:collapse;margin:10px 0 14px;font-size:14px;
  color:#cfcfd7}
.fixed-table th,.fixed-table td{border:1px solid rgba(255,255,255,.18);padding:7px 10px;
  text-align:center;font-variant-numeric:tabular-nums}
.fixed-table th{background:rgba(255,255,255,.05);font-weight:500;color:#dcdce3;
  border-bottom:1px solid rgba(255,255,255,.22)}
.fixed-table td{text-align:left}
.fixed-table td:last-child,th:last-child{text-align:right}
.fixed-table th:first-child,.fixed-table td:first-child{text-align:left}

.abac-table{margin:6px auto 6px;width:auto;min-width:440px}
.abac-table th{font-size:12.5px;letter-spacing:.14em;text-transform:uppercase;
  color:#dcdce3;border-bottom:2px solid rgba(255,255,255,.22)}
.abac-table td{padding:9px 12px;font-size:13.5px;line-height:1.5;color:#cfcfd7}
.abac-table .green-cell{background:#4ade80!important;color:#052e16!important;font-weight:600}
.q.pick table.fixed-table td.opt{display:table-cell;padding:7px 10px;cursor:pointer;border:1px solid rgba(255,255,255,.18);border-radius:0;background:rgba(255,255,255,.03);transition:background .3s}
.q.pick table.fixed-table td.opt:hover:not(.done){background:rgba(255,255,255,.08)}
.q.pick table.fixed-table td.opt:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:-2px}
.q.pick table.fixed-table td.opt.done{background:rgba(255,255,255,.07)}
.q.pick table.fixed-table td.opt.is-correct{background:rgba(34,197,94,.18)!important;color:#dcfce7;border-color:rgba(34,197,94,.5)}
.q.pick table.fixed-table td.opt.is-wrong{background:rgba(224,27,46,.14)!important;color:#ffd9dd;border-color:rgba(224,27,46,.5)}

.opt{display:flex;gap:12px;padding:9px 0;border-top:1px dashed rgba(255,255,255,.08)}
.opt:first-of-type{border-top:0}
.opt-k{flex:none;width:22px;height:22px;border-radius:50%;
  border:1px solid rgba(255,255,255,.16);
  display:grid;place-items:center;font-size:11px;font-weight:700;color:#dcdce3;
  margin-top:2px;background:rgba(255,255,255,.05)}
.opt-v{color:#cfcfd7}
.numitem{display:flex;gap:10px;padding:4px 0}
.numitem-k{flex:none;min-width:18px;font-weight:500;color:#8a8a93;font-variant-numeric:tabular-nums}
figure.fig{margin:18px auto 10px;border:1px solid rgba(255,255,255,.12);border-radius:16px;
  overflow:hidden;display:flex;justify-content:center;
  background:#fff;padding:10px;
  box-shadow:0 1px 0 rgba(255,255,255,.1) inset,0 18px 36px -28px #000}
figure.fig img{width:100%;height:auto;border-radius:9px}
figure.fig-table,figure.fig-block{border-color:rgba(255,255,255,.14)}
.q-meta{color:#77777f;font-size:11px;letter-spacing:.12em;text-transform:uppercase;
  padding-left:48px;margin-top:16px}
.q.bare .q-head{display:none}
.q.bare .q-body{padding-left:0}
.q.bare .q-meta{padding-left:0}

/* ---------- fancy layers ---------- */
.home::before{content:"";position:absolute;inset:0;pointer-events:none;z-index:1;
  background:radial-gradient(620px circle at var(--mx,50%) var(--my,0%),rgba(224,27,46,.16),transparent 65%)}

.topbar{position:relative;z-index:3;padding:22px 0 0}
.topbar-in{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{display:inline-flex;align-items:center;gap:10px;font-size:12px;font-weight:700;
  letter-spacing:.26em;text-transform:uppercase;color:#f2f2f4;white-space:nowrap}
.brand .dot{width:8px;height:8px;border-radius:50%;background:var(--red-2);
  box-shadow:0 0 0 4px rgba(224,27,46,.18),0 0 18px 2px rgba(255,51,71,.55);
  animation:pulse 2.6s var(--ease) infinite}
@keyframes pulse{0%,100%{transform:scale(1);opacity:.9}50%{transform:scale(1.28);opacity:1}}
.brand-sub{color:#6f6f78;font-weight:400;letter-spacing:.2em}
.brand-txt{font-size:10px;letter-spacing:.28em;color:#9a9aa2;font-weight:500}
.brand-name{font-size:clamp(15px,1.8vw,19px);letter-spacing:.32em;font-weight:700;
  background:linear-gradient(100deg,#fff,#ff9aa5 38%,#e01b2e 58%,#fff 82%);
  background-size:250% 100%;-webkit-background-clip:text;background-clip:text;
  color:transparent;-webkit-text-fill-color:transparent;
  animation:sheen 9s linear infinite;
  filter:drop-shadow(0 6px 18px rgba(224,27,46,.45))}
.pill{display:inline-flex;align-items:center;gap:8px;padding:8px 14px;border-radius:999px;
  border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.03);
  font-size:10.5px;letter-spacing:.18em;text-transform:uppercase;color:#9a9aa2;
  white-space:nowrap;
  transition:border-color .35s var(--ease),color .35s var(--ease)}
.pill b{color:#fff;letter-spacing:.2em}
.pill:hover{border-color:rgba(224,27,46,.5);color:#dcdce0}

.hero{padding:58px 0 40px}
.credit .name{display:inline-flex;gap:.02em;letter-spacing:.02em}
.credit .name b{display:inline-block;color:#fff;font-weight:700;
  animation:float 5s var(--ease) infinite}
.credit .name b:nth-child(1){color:var(--red-2)}
.credit .name b:nth-child(2){animation-delay:.14s}
.credit .name b:nth-child(3){animation-delay:.28s}
.credit .name b:nth-child(4){color:var(--red-2);animation-delay:.42s}
@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}

.stats{display:flex;gap:10px;flex-wrap:wrap;margin-top:8px}
.stat{flex:1 1 120px;min-width:118px;padding:14px 16px;border-radius:14px;
  border:1px solid rgba(255,255,255,.1);
  background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.012))}
.stat b{display:block;font-size:26px;font-weight:700;letter-spacing:-.02em;color:#fff;line-height:1.15}
.stat span{display:block;margin-top:6px;font-size:10.5px;letter-spacing:.18em;
  text-transform:uppercase;color:#85858d}

.marquee{position:relative;z-index:2;margin:34px -24px 0;overflow:hidden;
  border-top:1px solid rgba(255,255,255,.1);border-bottom:1px solid rgba(255,255,255,.1);
  background:rgba(255,255,255,.02);
  -webkit-mask-image:linear-gradient(90deg,transparent,#000 8%,#000 92%,transparent);
  mask-image:linear-gradient(90deg,transparent,#000 8%,#000 92%,transparent)}
.marquee-track{display:flex;width:max-content;animation:slide 52s linear infinite}
.marquee:hover .marquee-track{animation-play-state:paused}
.marquee span{display:inline-flex;align-items:center;gap:12px;padding:12px 20px;
  font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:#8d8d95;white-space:nowrap}
.marquee span::after{content:"";width:4px;height:4px;border-radius:50%;background:rgba(224,27,46,.85)}
@keyframes slide{from{transform:translate3d(0,0,0)}to{transform:translate3d(-50%,0,0)}}

.card{overflow:hidden;animation:cardIn .7s var(--ease) backwards;
  animation-delay:calc(var(--i,0) * 28ms)}
@keyframes cardIn{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
.card .wm{position:absolute;right:8px;bottom:2px;font-size:82px;font-weight:700;line-height:1;
  letter-spacing:-.07em;color:rgba(255,255,255,.045);pointer-events:none}
.card .shade{position:absolute;inset:0;border-radius:16px;pointer-events:none;
  background:linear-gradient(115deg,transparent 32%,rgba(255,255,255,.09) 48%,transparent 64%);
  transform:translateX(-120%);transition:transform .95s var(--ease)}
.card:hover .shade{transform:translateX(120%)}

footer.site{display:block;padding:44px 0 56px;text-align:center;border-top:0}
.credits-big{display:flex;flex-direction:column;align-items:center;gap:10px;padding:36px 20px;
  border:1px solid rgba(255,255,255,.1);border-radius:22px;
  background:radial-gradient(120% 160% at 50% 0,rgba(224,27,46,.17),transparent 62%),
    linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,.01))}
.credits-big .cb-label{font-size:10.5px;letter-spacing:.32em;text-transform:uppercase;color:#8a8a92}
.credits-big .cb-name{font-size:clamp(40px,9vw,78px);font-weight:700;letter-spacing:.16em;
  line-height:1;background:linear-gradient(180deg,#fff 32%,#e01b2e);
  -webkit-background-clip:text;background-clip:text;color:transparent;
  filter:drop-shadow(0 14px 44px rgba(224,27,46,.4))}
.credits-big .cb-note{font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:#6f6f78}
.foot-row{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;
  margin-top:22px;font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#6a6a72}

.progress{position:fixed;top:0;left:0;height:2px;width:0;z-index:60;
  background:linear-gradient(90deg,var(--red),var(--red-2));
  box-shadow:0 0 14px rgba(224,27,46,.55)}
.totop{position:fixed;right:22px;bottom:24px;z-index:50;width:46px;height:46px;border-radius:50%;
  border:1px solid rgba(255,255,255,.16);background:rgba(18,18,22,.72);
  backdrop-filter:blur(22px) saturate(160%);
  -webkit-backdrop-filter:blur(22px) saturate(160%);
  color:#dcdce3;display:grid;place-items:center;
  cursor:pointer;box-shadow:0 1px 0 rgba(255,255,255,.08) inset,0 14px 32px -18px #000;
  opacity:0;pointer-events:none;transform:translateY(10px);
  transition:opacity .35s var(--ease),transform .35s var(--ease),border-color .35s,color .35s}
.totop.on{opacity:1;pointer-events:auto;transform:none}
.totop:hover{border-color:var(--red);color:var(--red)}
.totop svg{width:16px;height:16px}

.q{position:relative}
.q::before{content:"";position:absolute;left:0;top:26px;bottom:26px;width:3px;
  border-radius:2px;background:var(--red);opacity:0;transform:scaleY(.35);
  transform-origin:top;transition:opacity .4s var(--ease),transform .4s var(--ease)}
.q:hover::before{opacity:.9;transform:none}

/* ---------- answer key (end of each chapter) ---------- */
.key{margin:46px 0 6px;border-radius:18px;overflow:hidden;position:relative;
  border:1px solid rgba(224,27,46,.26);
  background:radial-gradient(120% 190% at 10% 0,rgba(224,27,46,.22),transparent 58%),
    linear-gradient(180deg,#141417,#0a0a0c);
  box-shadow:0 26px 60px -38px rgba(224,27,46,.6)}
.key::after{content:"";position:absolute;inset:0;pointer-events:none;border-radius:18px;
  background:linear-gradient(115deg,transparent 36%,rgba(255,255,255,.05) 50%,transparent 64%);
  transform:translateX(-110%);transition:transform 1s var(--ease)}
.key:hover::after{transform:translateX(110%)}
.key-sum{display:flex;align-items:center;gap:14px;padding:18px 20px;cursor:pointer;
  list-style:none;color:#f4f4f6;user-select:none;position:relative;z-index:1}
.key-sum::-webkit-details-marker{display:none}
.key-sum:focus-visible{outline:2px solid var(--red-2);outline-offset:-2px}
.key-ic{flex:none;width:36px;height:36px;border-radius:11px;display:grid;place-items:center;
  border:1px solid rgba(255,51,71,.42);background:rgba(224,27,46,.15);color:var(--red-2)}
.key-ic svg{width:17px;height:17px}
.key-txt{display:flex;flex-direction:column;gap:3px;min-width:0}
.key-txt b{font-size:12px;letter-spacing:.22em;text-transform:uppercase}
.key-txt i{font-style:normal;font-size:11px;letter-spacing:.1em;color:#8c8c94}
.key-chev{margin-left:auto;flex:none;color:#9a9aa2;
  transition:transform .38s var(--ease),color .38s var(--ease)}
.key-chev svg{width:16px;height:16px;display:block}
.key[open] .key-chev{transform:rotate(180deg);color:var(--red-2)}
.key[open] .key-txt b{color:#fff}
.key-body{padding:2px 20px 20px;position:relative;z-index:1;
  animation:keyIn .45s var(--ease)}
@keyframes keyIn{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:none}}
.key-grid{display:flex;flex-wrap:wrap;gap:8px}
.kchip{display:flex;align-items:baseline;gap:8px;min-width:74px;white-space:nowrap;
  padding:9px 11px;border-radius:11px;
  border:1px solid rgba(255,255,255,.09);background:rgba(255,255,255,.035);
  transition:border-color .3s var(--ease),background .3s var(--ease),transform .3s var(--ease)}
.kchip:hover{border-color:rgba(255,51,71,.55);background:rgba(224,27,46,.14);
  transform:translateY(-2px)}
.kchip b{font-size:10.5px;font-weight:500;color:#87878f;font-variant-numeric:tabular-nums;
  min-width:1.2em}
.kchip i{font-style:normal;font-size:13.5px;font-weight:700;color:#fff;letter-spacing:.02em}
.kchip.kdash i{color:#6f6f78;font-weight:400}
.key-note{margin:14px 0 0;font-size:11px;line-height:1.65;color:#7c7c84}

/* ---------- home flourish ---------- */
.home::after{content:"";position:absolute;inset:0;pointer-events:none;z-index:1;
  background-image:radial-gradient(rgba(255,255,255,.12) 1px,transparent 1px);
  background-size:34px 34px;
  -webkit-mask-image:radial-gradient(130% 85% at 50% 0,#000 6%,transparent 68%);
  mask-image:radial-gradient(130% 85% at 50% 0,#000 6%,transparent 68%)}
.hero h1 em{background:linear-gradient(100deg,#ff3347,#ff8e9a,#e01b2e,#ff3347);
  background-size:300% 100%;-webkit-background-clip:text;background-clip:text;
  color:transparent;-webkit-text-fill-color:transparent;
  animation:sheen 9s linear infinite}
@keyframes sheen{from{background-position:0% 50%}to{background-position:300% 50%}}
.kicker{transition:color .4s var(--ease)}
.hero:hover .kicker{color:#e6e6ea}

/* ---------- iOS glass pass ---------- */
.home .card{backdrop-filter:blur(26px) saturate(160%);
  -webkit-backdrop-filter:blur(26px) saturate(160%);
  background:linear-gradient(180deg,rgba(255,255,255,.08),rgba(255,255,255,.02));
  border-color:rgba(255,255,255,.17);
  box-shadow:0 1px 0 rgba(255,255,255,.2) inset,0 24px 52px -34px rgba(0,0,0,.95)}
.home .card:hover{background:linear-gradient(180deg,rgba(255,255,255,.13),rgba(255,255,255,.04))}
.stat,.pill,.btn-ghost,.credits-big{backdrop-filter:blur(24px) saturate(160%);
  -webkit-backdrop-filter:blur(24px) saturate(160%);
  border-color:rgba(255,255,255,.2);
  box-shadow:0 1px 0 rgba(255,255,255,.22) inset,0 20px 44px -32px rgba(0,0,0,.9)}
.key{backdrop-filter:blur(26px) saturate(160%);
  -webkit-backdrop-filter:blur(26px) saturate(160%)}
.opt{transition:background .3s var(--ease),border-radius .3s var(--ease)}
.q-body .opt:hover:not(.done){background:rgba(255,255,255,.06)}

/* ---------- option picking ---------- */
.q.pick .opt{cursor:pointer;border-radius:12px;padding:9px 10px;margin:2px -6px;
  border-top-color:rgba(255,255,255,.06);
  transition:background .3s var(--ease),transform .3s var(--ease),
    box-shadow .3s var(--ease),color .3s var(--ease)}
.q.pick .opt:hover:not(.done){background:rgba(255,255,255,.06);transform:translateX(3px)}
.q.pick .opt:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:2px}
.opt::after{margin-left:auto;align-self:center;font-size:13px;font-weight:700;line-height:1;
  opacity:0;transform:scale(.55);transition:opacity .3s var(--ease),transform .3s var(--ease)}
.opt.is-correct{background:rgba(34,197,94,.12);
  box-shadow:0 0 0 1px rgba(34,197,94,.42) inset;animation:optPop .5s var(--ease)}
.opt.is-correct .opt-k{background:rgba(34,197,94,.2);border-color:rgba(34,197,94,.6);
  color:#7bf1a3}
.opt.is-correct .opt-v{color:#dcfce7}
.opt.is-correct::after{content:"\2713";color:#4ade80;opacity:1;transform:none}
.opt.is-wrong{background:rgba(224,27,46,.13);
  box-shadow:0 0 0 1px rgba(255,51,71,.42) inset;animation:optShake .45s var(--ease)}
.opt.is-wrong .opt-k{background:rgba(224,27,46,.22);border-color:rgba(255,51,71,.65);
  color:#ff9aa5}
.opt.is-wrong .opt-v{color:#ffd9dd}
.opt.is-wrong::after{content:"\2715";color:#ff5c6c;opacity:1;transform:none}
@keyframes optPop{0%{transform:scale(1)}40%{transform:scale(1.018)}100%{transform:scale(1)}}
@keyframes optShake{0%,100%{transform:translateX(0)}18%{transform:translateX(-4px)}
  38%{transform:translateX(4px)}58%{transform:translateX(-3px)}78%{transform:translateX(2px)}}
.q.pick.solved::before{background:#22c55e;opacity:.85}

.q-toast{margin:0;max-height:0;opacity:0;overflow:hidden;transform:translateY(-4px);
  transition:max-height .4s var(--ease),opacity .35s var(--ease),
    transform .35s var(--ease),margin-top .35s var(--ease)}
.q-toast.show{max-height:90px;opacity:1;transform:none;margin-top:14px}
.q-toast span{display:inline-block;padding:8px 14px;border-radius:999px;font-size:12.5px;
  line-height:1.4;color:#ffb3bb;border:1px solid rgba(255,51,71,.32);
  background:rgba(224,27,46,.12);box-shadow:0 10px 30px -20px rgba(224,27,46,.9);
  animation:toastIn .4s var(--ease)}
@keyframes toastIn{from{opacity:0;transform:translateY(6px) scale(.96)}
  to{opacity:1;transform:none}}

/* ---------- background shapes ---------- */
#home{position:relative;z-index:1}
#views{position:relative;z-index:1}
.shapes{position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden}
.shapes i{position:absolute;display:block;border-radius:50%;opacity:.55;
  animation:shapeDrift 36s var(--ease) infinite alternate}
.shapes i:nth-child(1){width:440px;height:440px;left:-140px;top:6%;
  border:1px solid rgba(255,255,255,.06);
  box-shadow:inset 0 0 140px -70px rgba(224,27,46,.55)}
.shapes i:nth-child(2){width:300px;height:300px;right:-90px;top:24%;filter:blur(26px);
  background:radial-gradient(circle,rgba(224,27,46,.15),transparent 68%);
  animation-delay:-9s}
.shapes i:nth-child(3){width:130px;height:130px;left:11%;bottom:15%;border-radius:26px;
  border:1px solid rgba(255,255,255,.055);animation:shapeSpin 64s linear infinite}
.shapes i:nth-child(4){width:7px;height:7px;left:27%;top:36%;
  background:rgba(255,51,71,.55);box-shadow:0 0 18px 4px rgba(255,51,71,.25);
  animation-delay:-14s}
.shapes i:nth-child(5){width:200px;height:200px;right:14%;bottom:6%;filter:blur(22px);
  background:radial-gradient(circle,rgba(96,124,255,.10),transparent 70%);
  animation-delay:-20s}
.shapes i:nth-child(6){width:76px;height:76px;left:50%;top:10%;
  border:1px dashed rgba(255,255,255,.08);
  animation:shapeSpin 96s linear infinite reverse}
@keyframes shapeDrift{from{transform:translate3d(0,0,0)}
  to{transform:translate3d(26px,-34px,0) scale(1.06)}}
@keyframes shapeSpin{from{transform:rotate(0)}to{transform:rotate(360deg)}}

/* motion */
.fade{opacity:0;transform:translateY(14px);transition:opacity .7s var(--ease),
  transform .7s var(--ease)}
.fade.in{opacity:1;transform:none}
body.paging .view{animation:viewIn .45s var(--ease)}
@keyframes viewIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){
  *{animation:none!important;transition:none!important}
  .fade{opacity:1;transform:none}
}
@media (max-width:640px){
  .hero{padding:52px 0 28px}
  .topbar{padding:16px 0 0}
  .brand{font-size:11px;letter-spacing:.2em}
  .brand-sub,.brand-txt{display:none}
  .brand-name{font-size:15px;letter-spacing:.28em}
  .pill{font-size:9.5px;letter-spacing:.14em;padding:7px 11px}
  .q-body{padding-left:0}
  .q-meta{padding-left:0}
  .opt{padding:8px 0}
  .chapter{padding:22px 16px 70px}
  .chapter header{padding:20px;border-radius:20px}
  .q{padding:20px 16px;border-radius:18px}
  figure.fig{max-width:100%!important;padding:7px;border-radius:14px}
}
'''

JS = r'''
const data = JSON.parse(document.getElementById('site-data').textContent);
const imgs = data.imgs;
const chapters = data.chapters;

function img(src){ return imgs[src] || ''; }

function fillImages(root){
  root.querySelectorAll('img[data-src]').forEach(el=>{
    const k = el.getAttribute('data-src');
    if (imgs[k]) el.src = imgs[k];
  });
}

function answerKey(ch){
  const rows = ch.items.map(q=>{
    const a = q.ans || '';
    return `<span class="kchip${a?'':' kdash'}" title="Question ${q.num}"><b>${q.num}</b><i>${a || '–'}</i></span>`;
  }).join('');
  return `
    <details class="key">
      <summary class="key-sum">
        <span class="key-ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
          stroke-width="2"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg></span>
        <span class="key-txt"><b>Answer key</b><i>${ch.items.length} question${ch.items.length===1?'':'s'} · options only</i></span>
        <span class="key-chev"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
          stroke-width="2"><path d="M6 9l6 6 6-6"/></svg></span>
      </summary>
      <div class="key-body">
        <div class="key-grid">${rows}</div>
        <p class="key-note">Chapter ${String(ch.n).padStart(2,'0')} · answers only, no explanations.
          A dash means that question's answer is highlighted inside its own table.</p>
      </div>
    </details>`;
}

function buildChapter(ch){
  const sec = document.createElement('section');
  sec.className = 'page view';
  sec.id = 'ch' + ch.n;
  sec.innerHTML = `
    <div class="bar"><div class="bar-in">
      <a class="back" href="#home"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
        stroke-width="2"><path d="M15 18l-6-6 6-6"/></svg>All chapters</a>
      <span class="meta">Chapter ${ch.n} of ${chapters.length}</span>
    </div></div>
    <div class="chapter">
      <header>
        <div class="no">Chapter ${String(ch.n).padStart(2,'0')}</div>
        <h1>${ch.title}</h1>
        <p class="lede">${ch.items.length} question${ch.items.length===1?'':'s'}</p>
      </header>
                  ${ch.items.map((q,i)=>`
        <article class="q fade${q.title?'':' bare'}${q.pick?' pick':''}"
          data-ans="${q.pick?q.ans:''}">
          <div class="q-head"><span class="q-no">${q.num}</span>
            ${q.title?`<h2 class="q-title">${q.title}</h2>`:''}</div>
          <div class="q-body">${q.body}</div>
          <div class="q-meta">PDF page ${q.page}</div>
        </article>`).join('')}
      ${answerKey(ch)}
    </div>`;
  return sec;
}

const root = document.getElementById('views');
const home = document.getElementById('home');
chapters.forEach(ch=>root.appendChild(buildChapter(ch)));
root.querySelectorAll('img[data-src]').forEach(el=>{
  el.src = imgs[el.getAttribute('data-src')] || '';
});

/* ---------- option picking ---------- */
function toastFor(q){
  let t = q.querySelector('.q-toast');
  if (!t) {
    t = document.createElement('div');
    t.className = 'q-toast';
    t.setAttribute('role', 'status');
    t.innerHTML = '<span>refer the pdf on the homepage to know the correct answer</span>';
    q.appendChild(t);
  }
  clearTimeout(t._timer);
  requestAnimationFrame(()=>t.classList.add('show'));
  t._timer = setTimeout(()=>{ t.classList.remove('show'); }, 6000);
}
function pickOption(opt){
  const q = opt.closest('.q');
  if (!q || opt.classList.contains('done')) return;
  const ans = (q.getAttribute('data-ans') || '').split('');
  const k = opt.getAttribute('data-k') || '';
  opt.classList.add('done');
  if (ans.indexOf(k) !== -1) {
    opt.classList.add('is-correct');
    const got = q.querySelectorAll('.opt.is-correct').length;
    if (got >= new Set(ans).size) q.classList.add('solved');
  } else {
    opt.classList.add('is-wrong');
    toastFor(q);
  }
}
document.addEventListener('click', e=>{
  const opt = e.target.closest && e.target.closest('.q.pick .opt');
  if (opt) pickOption(opt);
});
document.addEventListener('keydown', e=>{
  if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
  const opt = e.target.closest && e.target.closest('.q.pick .opt');
  if (!opt) return;
  e.preventDefault();
  pickOption(opt);
});
root.querySelectorAll('.q.pick .opt').forEach(o=>{
  o.tabIndex = 0;
  o.setAttribute('role', 'button');
  o.setAttribute('aria-label', 'Answer option ' + (o.getAttribute('data-k') || ''));
});

const io = new IntersectionObserver(es=>{
  es.forEach(e=>{ if(e.isIntersecting){ e.target.classList.add('in'); io.unobserve(e.target);} });
},{rootMargin:'0px 0px -8% 0px'});
function observeAll(){ document.querySelectorAll('.q.fade').forEach(el=>io.observe(el)); }
observeAll();

function show(){
  const h = location.hash.replace('#','');
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  if (h && h!=='home' && document.getElementById(h)) {
    home.style.display='none';
    const page = document.getElementById(h);
    page.classList.add('active');
    document.body.classList.remove('paging');
    void document.body.offsetWidth;
    document.body.classList.add('paging');
    window.scrollTo(0,0);
    page.querySelectorAll('.fade').forEach(el=>el.classList.add('in'));
  } else {
    home.style.display='block';
    window.scrollTo(0,0);
  }
}
window.addEventListener('hashchange', show);
show();

/* cursor glow on the home screen */
const homeEl = document.getElementById('home');
window.addEventListener('pointermove', e=>{
  if (homeEl.style.display === 'none' || !homeEl.offsetParent) return;
  homeEl.style.setProperty('--mx', e.clientX + 'px');
  homeEl.style.setProperty('--my', e.clientY + 'px');
}, {passive:true});

/* reading progress + back to top */
const bar = document.querySelector('.progress');
const toTop = document.querySelector('.totop');
function onScroll(){
  const el = document.documentElement;
  const max = el.scrollHeight - el.clientHeight;
  const onHome = home.style.display !== 'none';
  if (bar) bar.style.width = onHome ? '0%' : (max > 0 ? (el.scrollTop / max * 100) + '%' : '0%');
  if (toTop) toTop.classList.toggle('on', !onHome && el.scrollTop > 420);
}
window.addEventListener('scroll', onScroll, {passive:true});
if (toTop) toTop.addEventListener('click', ()=>window.scrollTo({top:0, behavior:'smooth'}));
const _show = show;
show = function(){ _show(); onScroll(); };
show();
'''

def page_html(ch):
    return ''

# build chapter markup server-side? No - generated in JS from JSON for size.
site_data = {
    'chapters': [{'n': c['n'], 'title': c['title'], 'items': c['items']} for c in chapters],
    'imgs': data_uris,
}

cards = '\n'.join(
    f'''<a class="card" href="#ch{c['n']}" style="--i:{i}">
      <span class="shade"></span>
      <span class="wm">{c['n']:02d}</span>
      <div class="top"><span class="no">{c['n']:02d}</span>
        <span class="qn">{len(c['items'])} Q</span></div>
      <h3>{esc(c['title'])}</h3>
      <div class="arrow">Open chapter <svg viewBox="0 0 24 24" fill="none"
        stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></div>
    </a>''' for i, c in enumerate(chapters))

ticker_items = ''.join(
    f'<span>{c["n"]:02d} · {esc(c["title"].split(",")[0][:34])}</span>' for c in chapters)
ticker = ticker_items * 2

ICON = ("data:image/svg+xml,"
        "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
        "%3Crect width='64' height='64' rx='14' fill='%230b0b0d'/%3E"
        "%3Cpath d='M14 48V16l18 21 18-21v32h-8V32L32 43 22 32v16z' fill='%23ff3b4d'/%3E"
        "%3C/svg%3E")

TRACKING = '''<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-W6643F8T"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
</script>'''

html_doc = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ACCA MA — Complete Studyhub Questions by MEOW</title>
<link rel="icon" type="image/svg+xml" href="{ICON}">
<meta name="description" content="All ACCA MA Studyhub questions, chapter by chapter, with a collapsible answer key at the end of every chapter.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto:wght@300;400;500;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
{TRACKING}
</head>
<body>

<div class="shapes" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>

<div id="home" class="home">
  <div class="aura"><span></span><span></span><span></span></div>
  <div class="grain"></div>
  <div class="wrap">
    <div class="topbar">
      <div class="topbar-in">
        <a class="brand" href="#home" aria-label="All credits to MEOW">
          <span class="dot"></span>
          <span class="brand-txt">All credits to</span>
          <span class="brand-name">MEOW</span></a>
        <span class="pill"><b>{len(chapters)}</b>&nbsp;chapters&nbsp;·&nbsp;<b>{total}</b>&nbsp;questions</span>
      </div>
    </div>
    <div class="hero">
      <div class="kicker">ACCA Management Accounting · Studyhub</div>
      <h1>Complete<br><em>Questions</em><br><span class="out">Chapter Wise</span></h1>
      <p class="sub">The answers are at the end of each chapter.</p>
      <div class="credit">
        <span class="label">All credits to</span>
        <span class="name"><b>M</b><b>E</b><b>O</b><b>W</b></span>
      </div>
      <div class="stats">
        <div class="stat"><b>{len(chapters)}</b><span>Chapters</span></div>
        <div class="stat"><b>{total}</b><span>Questions</span></div>
        <div class="stat"><b>{len(chapters)}</b><span>Answer keys</span></div>
      </div>
      <div class="cta">
        <a class="btn btn-primary" href="#ch1">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M4 19.5V6a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/></svg>
          Start with Chapter 1
        </a>
        <a class="btn btn-ghost" href="https://drive.google.com/file/d/1TzUup2zFMrTLTt87kQVqq6yKfIyuokWG/view?usp=sharing"
           target="_blank" rel="noopener">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>
            <path d="M14 3v5h5M9 13h6M9 17h4"/></svg>
          Studyhub Questions PDF Link
        </a>
      </div>
    </div>

    <div class="marquee" id="chapters"><div class="marquee-track">{ticker}</div></div>

    <div class="chapters">
      <div class="chapters-head">
        <h2>Chapters</h2>
        <span class="count">{len(chapters)} chapters · {total} questions</span>
      </div>
      <div class="grid">
{cards}
      </div>
    </div>

    <footer class="site">
      <div class="credits-big">
        <span class="cb-label">All credits to</span>
        <span class="cb-name">MEOW</span>
        <span class="cb-note">Compiled &amp; shared by MEOW</span>
      </div>
      <div class="foot-row">
        <span>ACCA MA · Studyhub Questions</span>
        <span>Answers hidden · Chapter wise</span>
      </div>
    </footer>
  </div>
</div>

<div class="progress"></div>
<button class="totop" aria-label="Back to top">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
    <path d="M12 19V5M6 11l6-6 6 6"/></svg>
</button>

<div id="views"></div>

<script id="site-data" type="application/json">{json.dumps(site_data, separators=(',', ':'))}</script>
<script>{JS}</script>
</body>
</html>
'''

with open('index.html', 'w') as f:
    f.write(html_doc)
print('written index.html', round(os.path.getsize('index.html') / 1e6, 2), 'MB')
