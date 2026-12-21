#!/usr/bin/env python3
"""Build the single-file study site from raw_questions.json + assets/."""
import json, re, os, sys, base64, html, zipfile
from collections import defaultdict

# Absolute origin used by the share metadata. Override it when hosting a copy
# somewhere else so link previews point at that copy's own image:
#   SITE_URL=https://example.com python3 build.py
SITE_URL = os.environ.get(
    'SITE_URL', 'https://accameow.vercel.app'
).rstrip('/')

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

# ---------------------------------------------------------------- table wrap
# Hand-written tables in overrides can be wider than a phone screen; wrap each
# table in a scroll container so it never forces the whole page sideways.
TABLE_RE = re.compile(r'<table\b.*?</table>', re.S)

def wrap_tables(body):
    if '<table' not in body:
        return body
    return TABLE_RE.sub(
        lambda m: '<div class="table-scroll">' + m.group(0) + '</div>', body)

# ------------------------------------------------------------- build checks
# Heuristics that catch extraction/override damage before it ships (the kind
# of bug where an option block stops mid-sentence).
OPT_TEXT_RES = (
    re.compile(r'<span class="opt-v">(.*?)</span>', re.S),
    re.compile(r'<td class="opt"[^>]*>(.*?)</td>', re.S),
    re.compile(r'<th class="opt"[^>]*>(.*?)</th>', re.S),
)
DANGLE_ARTICLES = {'a', 'an', 'the'}
DANGLE_TAIL = {
    'of', 'in', 'to', 'for', 'and', 'or', 'with', 'by', 'from', 'at', 'on',
    'as', 'per', 'into', 'than', 'that', 'which', 'is', 'are', 'be', 'its',
    'their', 'this', 'these', 'those', 'each', 'every', 'within', 'between',
    'about', 'against', 'under', 'over', 'because', 'although', 'where',
    'when', 'while',
}

def option_texts(body):
    out = []
    for rx in OPT_TEXT_RES:
        for m in rx.finditer(body):
            t = re.sub(r'<[^>]+>', ' ', m.group(1))
            t = html.unescape(re.sub(r'\s+', ' ', t)).strip()
            if t and t != '&nbsp;':
                out.append(t)
    return out

def looks_truncated(text):
    toks = re.findall(r"[A-Za-z0-9$%.,'\u2019/+-]+", text)
    if not toks:
        return False
    raw = toks[-1].rstrip('.,')
    last = raw.lower()
    # "Graph A" / "Project A" are complete labels, not dangling articles
    if last == 'a' and raw == 'A' and len(toks) <= 3:
        return False
    if last in DANGLE_ARTICLES:
        return True
    return last in DANGLE_TAIL and len(toks) >= 4

def run_checks(chapters, assets_dir='assets'):
    problems, notes = [], []
    for ch in chapters:
        for it in ch['items']:
            where = 'CH%d Q%d' % (ch['n'], it['num'])
            body = it['body']
            labels = sorted(set(re.findall(r'data-k="([A-D])"', body)))
            if labels and len(labels) not in (2, 4):
                problems.append('%s: %d option label(s) (%s)'
                                % (where, len(labels), ', '.join(labels)))
            for t in option_texts(body):
                if looks_truncated(t):
                    problems.append('%s: option looks cut off \u2014 \u201c\u2026%s\u201d'
                                    % (where, t[-48:]))
            for src in sorted(set(re.findall(r'data-src="([^"]+)"', body))):
                if not os.path.exists(os.path.join(assets_dir, src)):
                    problems.append('%s: missing figure file %s/%s'
                                    % (where, assets_dir, src))
            if it['empty']:
                notes.append('%s: no extracted content' % where)
            if not it['ans']:
                notes.append('%s: no answer recorded' % where)
    return problems, notes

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
<table class="fixed-table abac-table tf-table" data-key="TATA">
  <tr>
    <th>Statement</th>
    <th>Traditional Absorption</th>
    <th>Activity based</th>
  </tr>
  <tr>
    <td>Overheads are allocated to cost pools</td>
    <td class="tf-cell" data-stmt="T">&nbsp;</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
  </tr>
  <tr>
    <td>Recognises the diversity and complexity of operations</td>
    <td class="tf-cell" data-stmt="T">&nbsp;</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
  </tr>
  <tr>
    <td>Tends to apportion a greater share of overheads to high volume products</td>
    <td class="tf-cell" data-stmt="T">&nbsp;</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
  </tr>
  <tr>
    <td>Uses both volume related and transaction based cost drivers</td>
    <td class="tf-cell" data-stmt="T">&nbsp;</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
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
<p style="margin-bottom:10px">9. Are the following statements about data true or false?</p>
<table class="fixed-table tf-table" data-key="FF">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Primary data is usually less expensive to produce than secondary data because it is available from within the organisation</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. All data can be classified as either discrete or continuous</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 22 (index 21) question 10 — expected value table + options (reformatted from PDF literal text); ans CD
    # Chapter 21 (index 20) question 9 — diagram type: line graph (energy costs); ans B
    (20, 9): '''
<p style="margin-bottom:10px">A cost accountant needs to ascertain whether energy costs in the factory are variable or semi variable. For each working day last week, he recorded daily output and the associated energy cost for the day. He has plotted the values on the diagram below, where the horizontal axis shows each day's output in units and the vertical axis shows the total energy cost for the day.</p>
<img class="fig" data-src="d642e1e14a7d85e7.png" alt="Line graph of energy cost against daily output" style="max-width:100%">
<p style="margin-bottom:10px">9. Which of the following describes the diagram?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Scatter diagram</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Line graph</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Bar chart</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Component bar chart</span></div>
''',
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
    # Chapter 5 (index 4) question 1 — budgeted fixed overhead cost per unit; ans D
    (4, 1): '''
<p style="margin-bottom:10px">A company manufactures two products, X and Y, in a factory divided into two production cost centres, Primary and Finishing. The following budgeted data are available:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost centre</th>
    <th>Primary</th>
    <th>Finishing</th>
  </tr>
  <tr>
    <td style="text-align:left">Allocated and apportioned fixed overhead costs</td>
    <td>$96,000</td>
    <td>$82,500</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour minutes per unit:</td>
    <td></td>
    <td></td>
  </tr>
  <tr>
    <td style="text-align:left">&nbsp;&nbsp;Product X</td>
    <td>36</td>
    <td>25</td>
  </tr>
  <tr>
    <td style="text-align:left">&nbsp;&nbsp;Product Y</td>
    <td>48</td>
    <td>35</td>
  </tr>
</table>
<p style="margin-bottom:10px">Budgeted production is 6,000 units of product X and 7,500 units of product Y. Fixed overhead costs are to be absorbed on a direct labour hour basis.</p>
<p style="margin-bottom:10px">What is the budgeted fixed overhead cost per unit for product Y?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$11</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$12</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$14</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$15</span></div>
''',
    # Chapter 7 (index 6) question 3 — physical unit method, closing inventory of HH; ans $36900
    (6, 3): '''<p style="margin-bottom:10px">Two products G and H are created from a joint process. G can be sold immediately after split-off. H requires further processing into product HH before it is in a saleable condition. There are no opening inventories and no work in progress of products G, H or HH. The following data are available for the last period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Total joint production costs</td>
    <td>450,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Further processing costs of product H</td>
    <td>66,000</td>
  </tr>
</table>
<table class="fixed-table" style="margin-top:8px">
  <tr>
    <th style="text-align:left">Product</th>
    <th>Production units</th>
    <th>Closing inventory</th>
  </tr>
  <tr>
    <td style="text-align:left">G</td>
    <td>345,000</td>
    <td>20,000</td>
  </tr>
  <tr>
    <td style="text-align:left">HH</td>
    <td>230,000</td>
    <td>34,500</td>
  </tr>
</table>
<p style="margin-bottom:10px">3. Using the physical unit method for apportioning joint production costs, what was the total cost of the closing inventory of product HH for the last period? (Answer in $)</p>''',
    # Chapter 7 (index 6) question 1 — joint production costs apportioned to product J; ans D
    (6, 1): '''
<p style="margin-bottom:10px">A company uses a joint production process. Data for last month is as follows:</p>
<p style="margin-bottom:10px">Total joint production costs were $450,000. There were no opening inventories. Product G can be sold immediately after split-off. Product H requires further processing into product HH before it is saleable.</p>
<p style="margin-bottom:10px">The further processing costs of product H were $66,000.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Product</th>
    <th>Production units</th>
    <th>Closing inventory</th>
  </tr>
  <tr>
    <td style="text-align:left">G</td>
    <td>345,000</td>
    <td>20,000</td>
  </tr>
  <tr>
    <td style="text-align:left">HH</td>
    <td>230,000</td>
    <td>34,500</td>
  </tr>
</table>
<p style="margin-bottom:10px">Using the physical unit method for apportioning joint production costs, what were the joint production costs apportioned to product J for last month?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$63,800</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$64,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$66,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$68,200</span></div>
''',
    # Chapter 18 (index 17) question 2 — expected production cost; ans C
    (17, 2): '''
<p style="margin-bottom:10px">Ratty has budgeted next month's sales at 2,500 units. Opening and closing inventories are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Opening</th>
    <th>Closing</th>
  </tr>
  <tr>
    <td style="text-align:left">Finished goods (units)</td>
    <td>2,000</td>
    <td>2,500</td>
  </tr>
  <tr>
    <td style="text-align:left">Raw materials (kilos)</td>
    <td>400</td>
    <td>1,400</td>
  </tr>
  <tr>
    <td style="text-align:left">Work in progress</td>
    <td>&ndash;</td>
    <td>&ndash;</td>
  </tr>
</table>
<p style="margin-bottom:10px">Each item of finished goods requires:</p>
<ul style="margin:5px 0 5px 20px">
  <li>2 kilos of direct material at $3 a kilo</li>
  <li>1 hour of direct labour at $11 per hour</li>
  <li>Factory overhead is applied at $7 per direct labour hour</li>
</ul>
<p style="margin-bottom:10px">What is the expected production cost for next month?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$51,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$57,600</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$72,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$75,000</span></div>
''',
    # Chapter 23 (index 22) question 47 — actual profit for the period; ans D
    (22, 47): '''
<p style="margin-bottom:10px">An organisation uses standard absorption costing. The following variances occurred last period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume profit</td>
    <td>$10,100 Adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$4,200 Favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Material price</td>
    <td>$2,300 Favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Labour efficiency</td>
    <td>$500 Adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead expenditure</td>
    <td>$1,800 Adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead volume</td>
    <td>$2,000 Adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead capacity</td>
    <td>$1,500 Favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead efficiency</td>
    <td>$3,500 Adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">The standard profit from actual sales for the period was $240,000.</p>
<p style="margin-bottom:10px">What was the actual profit for the period?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$230,100</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$232,100</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$240,200</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$242,200</span></div>
''',
    # Chapter 5 (index 4) question 4 — service cost centre reapportionment (reciprocal/repeated); ans D
    (4, 4): '''
<p style="margin-bottom:10px">A factory consists of two production cost centres (P and Q) and two service cost centres (X and Y). The total allocated and apportioned overhead for each is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>P</th>
    <th>Q</th>
    <th>X</th>
    <th>Y</th>
  </tr>
  <tr>
    <td style="text-align:left">Overheads</td>
    <td>$95,000</td>
    <td>$82,000</td>
    <td>$46,000</td>
    <td>$30,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">It has been estimated that each service cost centre does work for the other cost centres in the following proportions:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>P</th>
    <th>Q</th>
    <th>X</th>
    <th>Y</th>
  </tr>
  <tr>
    <td style="text-align:left">Percentage of service cost centre X to</td>
    <td>40%</td>
    <td>40%</td>
    <td>&ndash;</td>
    <td>20%</td>
  </tr>
  <tr>
    <td style="text-align:left">Percentage of service cost centre Y to</td>
    <td>30%</td>
    <td>60%</td>
    <td>10%</td>
    <td>&ndash;</td>
  </tr>
</table>
<p style="margin-bottom:10px">After the reapportionment of service cost centre costs has been carried out using a method that fully recognises the reciprocal service arrangements between the service cost centres, what is the total overhead for production cost centre P?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$122,400</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$124,716</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$126,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$127,000</span></div>
''',
    # Chapter 5 (index 4) question 10 — repeated distribution method; ans $75467
    (4, 10): '''
<p style="margin-bottom:10px">An accountant is using the repeated distribution method to reapportion service department costs. The following table shows the work she has done so far. Figures that are yet to be calculated are shown as "???".</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Production<br>department 1</th>
    <th>Production<br>department 2</th>
    <th>Service<br>department X</th>
    <th>Service<br>department Y</th>
  </tr>
  <tr>
    <td style="text-align:left">Apportioned and allocated production overheads</td>
    <td></td>
    <td></td>
    <td></td>
    <td></td>
  </tr>
  <tr>
    <td style="text-align:left">Service department X</td>
    <td>8,000</td>
    <td>10,000</td>
    <td>(20,000)</td>
    <td>2,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Service department Y</td>
    <td>7,200</td>
    <td>4,200</td>
    <td>600</td>
    <td>(12,000)</td>
  </tr>
  <tr>
    <td style="text-align:left">Service department X</td>
    <td>???</td>
    <td>???</td>
    <td>(600)</td>
    <td>0</td>
  </tr>
  <tr>
    <td style="text-align:left"><b>Total production overhead</b></td>
    <td><b>???</b></td>
    <td><b>???</b></td>
    <td>0</td>
    <td>0</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the total production overhead for production department 1 after the remaining reapportionment of the overheads of service department X (to the nearest $)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">67,600</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">75,500</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">75,467</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">80,000</span></div>
''',
    # Chapter 5 (index 4) question 11 — apportioned fixed overheads for department 1; ans $124000
    (4, 11): '''
<p style="margin-bottom:10px">Estimates for fixed overhead costs are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Rent</td>
    <td>140,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Depreciation</td>
    <td>80,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Repairs and maintenance</td>
    <td>40,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">Other details available are:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Department 1</th>
    <th>Department 2</th>
    <th>Department 3</th>
  </tr>
  <tr>
    <td style="text-align:left">Floor space (m&sup2;)</td>
    <td>12,000</td>
    <td>10,000</td>
    <td>6,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Number of factory employees</td>
    <td>20</td>
    <td>25</td>
    <td>30</td>
  </tr>
  <tr>
    <td style="text-align:left">Asset value</td>
    <td>$160,000</td>
    <td>$120,000</td>
    <td>$40,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Maintenance time</td>
    <td>60%</td>
    <td>20%</td>
    <td>20%</td>
  </tr>
  <tr>
    <td style="text-align:left">Number of office staff</td>
    <td>15</td>
    <td>18</td>
    <td>26</td>
  </tr>
  <tr>
    <td style="text-align:left">Materials consumed</td>
    <td>$260,000</td>
    <td>$120,000</td>
    <td>$40,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Labour hours</td>
    <td>50,250</td>
    <td>31,700</td>
    <td>50,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">What are the apportioned fixed overheads for department 1? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">120,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">124,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">130,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">136,000</span></div>
''',
    # Chapter 13 (index 12) question 6 — four quarter moving average; ans A
        # Chapter 13 (index 12) question 6 — four quarter moving average; ans A
    (12, 6): '''
<p style="margin-bottom:10px">The table below shows the sales units for a company for the last two years:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Quarter</th>
    <th>Sales (units)</th>
    <th>Four quarter moving total (units)</th>
  </tr>
  <tr>
    <td style="text-align:left">20X6</td>
    <td>1</td>
    <td>1,100</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">20X6</td>
    <td>2</td>
    <td>1,700</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">20X6</td>
    <td>3</td>
    <td>1,900</td>
    <td>7,000</td>
  </tr>
  <tr>
    <td style="text-align:left">20X6</td>
    <td>4</td>
    <td>2,300</td>
    <td>9,000</td>
  </tr>
  <tr>
    <td style="text-align:left">20X7</td>
    <td>1</td>
    <td>3,100</td>
    <td>11,000</td>
  </tr>
  <tr>
    <td style="text-align:left">20X7</td>
    <td>2</td>
    <td>3,700</td>
    <td>13,200</td>
  </tr>
  <tr>
    <td style="text-align:left">20X7</td>
    <td>3</td>
    <td>4,100</td>
    <td>&nbsp;</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the four quarter centred moving average of sales units for quarter 4, 20X6?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">2,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">5,025</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">5,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">10,000</span></div>
''',
    # Chapter 21 (index 20) question 7 — revenue by product (stacked bar chart); ans B
    # Chapter 21 (index 20) question 7 — revenue by product (stacked bar chart); ans B
    (20, 7): '''
<p style="margin-bottom:10px">A manufacturer of washing powder makes and sells three brands; White, Colour and Enviro. The following chart shows total revenue for the three products for the last two years:</p>
<img class="fig" data-src="dbbfbb8932b87235.png" alt="Stacked bar chart of revenue by product for Year 1 and Year 2" style="max-width:100%">
<p style="margin-bottom:10px">The following statements have been made about the information shown by the chart:</p>
<div class="numitem"><span class="numitem-k">1</span><span>Total revenue was higher in Year 2 than in Year 1</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>Revenue from White was higher than revenue from each of the other two brands in both years</span></div>
<div class="numitem"><span class="numitem-k">3</span><span>Revenue from Enviro was higher in Year 2 than in Year 1</span></div>
<p style="margin-bottom:10px">7. Which statements are TRUE?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1 and 2 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">1 and 3 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2 and 3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">1, 2 and 3</span></div>
''',

    # Chapter 23 (index 22) question 39 — budgeted profit from variances; ans A
    (22, 39): '''
<p style="margin-bottom:10px">A company uses an absorption costing system. Last month the actual profit was $500,000. The only variances recorded for the month were as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount ($000)</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume variance</td>
    <td>10 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overhead capacity variance</td>
    <td>30 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overhead efficiency variance</td>
    <td>40 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overhead volume variance</td>
    <td>10 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overhead expenditure variance</td>
    <td>50 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour efficiency variance</td>
    <td>15 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the budgeted profit for last month?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$485,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$495,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$505,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$515,000</span></div>
''',
    # Chapter 4 (index 3) question 6 — differential piece-rate; amount payable to employee A; ans B
    (3, 6): '''
<p style="margin-bottom:10px">A company operates a differential piece-rate system and the following weekly rates have been set:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Units produced</th>
    <th>Rate per unit</th>
  </tr>
  <tr>
    <td style="text-align:left">1-500 units</td>
    <td>$0.20 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">501-600 units</td>
    <td>$0.25 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">601 units and above</td>
    <td>$0.55 per unit</td>
  </tr>
</table>
<p style="margin-bottom:10px">Employee A has produced 800 units in 45 hours worked.</p>
<p style="margin-bottom:10px">There is a guaranteed minimum wage of $5 per hour for a 40-hour week paid to all employees.</p>
<p style="margin-bottom:10px">What is the amount payable to employee A?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$200</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$235</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$435</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$440</span></div>
''',
    # Chapter 8 (index 7) question 3 — graphs of total materials cost behaviour; ans A
    # Chapter 8 (index 7) question 8 — graphs of total cost of telephone services; ans A
    # Chapter 23 (index 22) question 44 — total variable cost variance; ans A
    # Chapter 15 (index 14) question 3 — Excel formula; ans D
    # Chapter 14 (index 13) question 3 — Laspeyre price index; ans C
    (13, 3): '''
<p style="margin-bottom:10px">The following table shows information relating to four different materials which are used by a manufacturing company in 20X5 and 20X6:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Material</th>
    <th>20X5<br>P&#8320; ($)</th>
    <th>20X5<br>Q&#8320; (units)</th>
    <th>20X6<br>P&#8345; ($)</th>
    <th>20X6<br>Q&#8345; (units)</th>
  </tr>
  <tr>
    <td style="text-align:left">1</td>
    <td>2.00</td>
    <td>4,000</td>
    <td>2.40</td>
    <td>5,000</td>
  </tr>
  <tr>
    <td style="text-align:left">2</td>
    <td>1.50</td>
    <td>2,000</td>
    <td>1.75</td>
    <td>2,300</td>
  </tr>
  <tr>
    <td style="text-align:left">3</td>
    <td>0.80</td>
    <td>3,000</td>
    <td>0.95</td>
    <td>3,700</td>
  </tr>
  <tr>
    <td style="text-align:left">4</td>
    <td>1.25</td>
    <td>4,000</td>
    <td>1.40</td>
    <td>3,500</td>
  </tr>
</table>
<p style="margin-bottom:10px">Where P = Price and Q = Quantity</p>
<p style="margin-bottom:10px">What is the Laspeyre price index for 20X6 (using 20X5 as the base year)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">112</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">113</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">117</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">119</span></div>
''',
    # Chapter 15 (index 14) question 1 — spreadsheet formula for production units; ans D
    (14, 1): '''
<p style="margin-bottom:10px">An accountant is preparing a spreadsheet to budget production units for the first quarter.</p>
<table class="fixed-table sheet-table">
  <thead>
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>B<span>January</span></th>
    <th>C<span>February</span></th>
    <th>D<span>March</span></th>
  </tr>
  </thead>
  <tbody>
  <tr>
    <td>Production budget</td>
    <td></td>
    <td></td>
    <td></td>
  </tr>
  <tr>
    <td>Sales (units)</td>
    <td>5,000</td>
    <td>6,000</td>
    <td>8,000</td>
  </tr>
  <tr>
    <td>Production (units)</td>
    <td class="sheet-blank">?</td>
    <td class="sheet-blank">?</td>
    <td class="sheet-blank">?</td>
  </tr>
  </tbody>
</table>
<p style="margin-bottom:10px">It is company policy to always maintain finished goods inventory at a level equal to 30% of next month\'s forecast sales.</p>
<p style="margin-bottom:10px">Which formula should be entered in cell B5 (production units for January)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">=5000-6000*0.3+5000*0.3</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">=1.3*C5-D5*0.3</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">=C5+C5*0.3-0.7*D5</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">=C5+(D5-C5)*0.3</span></div>
''',
    # Chapter 15 (index 14) question 3 — spreadsheet contribution formula; ans D
    # (the extractor split the question around the spreadsheet image and read
    # the four A-D formulas as numbered notes, so the options were not clickable)
    (14, 3): '''
<p style="margin-bottom:10px">The following spreadsheet shows the calculation of a company\'s profit:</p>
<figure class="fig fig-image" style="max-width:520px"><img data-src="b2acdc3ab115a641.png" alt="Spreadsheet showing sales revenue $20,000, variable production costs $5,000, fixed production costs $3,000, gross profit $12,000, variable selling costs $1,000, fixed selling costs $500 and profit $10,500"></figure>
<p style="margin-bottom:10px">Which formula would calculate contribution?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">=B2 - B3</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">=B5 - B6</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">=B8 + B7</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">=B8 + B7 + B4</span></div>
''',
    # Chapter 23 (index 22) question 41 — actual contribution from standard + variances; ans $46500
    (22, 41): '''
<p style="margin-bottom:10px">A company uses standard marginal costing. Last month, when all sales were at the standard selling price, the standard contribution from actual sales was $50,000 and the following variances arose:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Total variable costs variance</td>
    <td>$3,500 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Total fixed costs variance</td>
    <td>$1,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution variance</td>
    <td>$2,000 favourable</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the actual contribution for last month? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$46,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$47,500</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$48,500</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$49,500</span></div>
''',
    # Chapter 6 (index 5) question 8 — absorption vs marginal costing; which statements are true; ans D
    (5, 8): '''
<p style="margin-bottom:10px">The following data is available on the production and sales for the first three years of a company\'s new product:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Year 1</th>
    <th>Year 2</th>
    <th>Year 3</th>
  </tr>
  <tr>
    <td style="text-align:left">Production units</td>
    <td>5,000</td>
    <td>6,000</td>
    <td>4,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales units</td>
    <td>4,000</td>
    <td>6,000</td>
    <td>5,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">Variable costs per unit, selling price and total fixed costs per year were constant over the three-year period. The company is considering the use of either marginal or absorption costing.</p>
<p style="margin-bottom:10px">Which of the following statements is/are true?</p>
<div class="numitem"><span class="numitem-k">1</span><span>Absorption costing will show a lower profit than marginal costing in Year 1</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>Marginal costing will show a lower closing inventory valuation than absorption costing in Year 2</span></div>
<div class="numitem"><span class="numitem-k">3</span><span>Total profit over the three-year period will be the same under both methods</span></div>
<p style="margin-bottom:10px">Which statements are correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">2 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">2 and 3</span></div>
''',
    # Chapter 2 (index 1) question 8 — FIFO closing inventory; ans $5300
    (1, 8): '''
<p style="margin-bottom:10px">The following information relates to the receipts and issues of materials at S Co for the month of August:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Date</th>
    <th>Units received</th>
    <th>Units issued</th>
  </tr>
  <tr>
    <td style="text-align:left">3 August</td>
    <td>400 @ $17 each</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">5 August</td>
    <td>250 @ $18 each</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">12 August</td>
    <td>&nbsp;</td>
    <td>120</td>
  </tr>
  <tr>
    <td style="text-align:left">18 August</td>
    <td>&nbsp;</td>
    <td>480</td>
  </tr>
  <tr>
    <td style="text-align:left">25 August</td>
    <td>275 @ $16 each</td>
    <td>&nbsp;</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the value of closing inventory using the FIFO method of inventory valuation? (Write your answer using numbers and a decimal point if needed. Do not include any symbols or commas.) (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$5,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$5,100</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$5,200</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$5,300</span></div>
''',
    # Chapter 23 (index 22) question 37 — actual contribution; ans $41000
    (22, 37): '''
<p style="margin-bottom:10px">A company uses marginal costing. Last month the standard contribution on actual sales was $40,000 and the following variances arose:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price variance</td>
    <td>$1,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume variance</td>
    <td>$3,500 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead expenditure variance</td>
    <td>$2,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">There were no variable cost variances last month.</p>
<p style="margin-bottom:10px">What was the actual contribution for last month? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$37,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$39,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$41,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$42,500</span></div>
''',
    # Chapter 22 (index 21) question 13 — descriptive vs inferential analysis; classification table
    # Chapter 22 (index 21) question 13 — descriptive vs inferential analysis; classification table; ans B (inferential)
    # Chapter 22 (index 21) question 13 — descriptive vs inferential analysis; classification table; ans B (inferential)
    (21, 13): '''
<p style="margin-bottom:10px">13. Do the following statements relate to descriptive or inferential analysis?</p>
<table class="fixed-table tf-table" data-key="DDI">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>Descriptive</th>
    <th>Inferential</th>
  </tr>
  <tr>
    <td style="text-align:left">Examples include the mean, median and mode</td>
    <td class="tf-cell" data-stmt="descriptive">&nbsp;</td>
    <td class="tf-cell" data-stmt="inferential">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">It doesn't allow for conclusions to be drawn</td>
    <td class="tf-cell" data-stmt="descriptive">&nbsp;</td>
    <td class="tf-cell" data-stmt="inferential">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">An example includes regression analysis</td>
    <td class="tf-cell" data-stmt="descriptive">&nbsp;</td>
    <td class="tf-cell" data-stmt="inferential">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 23 (index 22) question 2 — standard cost definition; option D ends "period"
    (22, 2): '''
<p style="margin-bottom:10px">2. What is a standard cost?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">The planned unit cost of a product, component or service in a period</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">The budgeted cost ascribed to the level of activity achieved in a budget centre in a control period</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">The budgeted production cost ascribed to the level of activity in a budget period</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">The budgeted non-production cost for a product, component or service in a period</span></div>
''',
    # Chapter 23 (index 22) question 46 — actual contribution for the period; ans A ($295000)
    (22, 46): '''
<p style="margin-bottom:10px">An organisation uses standard marginal costing. Last period the following results were recorded:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Actual sales units</td>
    <td>5,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Standard contribution per unit</td>
    <td>$60</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price variance</td>
    <td>$5,000 Adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution variance</td>
    <td>$8,000 Favourable</td>
  </tr>
</table>
<p style="margin-bottom:10px">No other variances arose last period.</p>
<p style="margin-bottom:10px">What was the actual contribution for the period?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$295,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$305,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$303,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$297,000</span></div>
''',
    # Chapter 6 (index 5) question 3 — absorption vs marginal costing profit; ans $30000
    (5, 3): '''<p style="margin-bottom:10px">The following budgeted information relates to a manufacturing company for the next period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Units</th>
    <th style="text-align:left">&nbsp;</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Production</td>
    <td>14,000</td>
    <td style="text-align:left">Fixed production costs</td>
    <td>60,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales</td>
    <td>12,500</td>
    <td style="text-align:left">Fixed selling costs</td>
    <td>12,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The normal level of activity is 15,000 units per period.</p>
<p style="margin-bottom:10px">Using absorption costing the profit for the next period has been calculated as $36,000.</p>
<p style="margin-bottom:10px">3. What is the profit for the next period using marginal costing? (Answer in $)</p>''',
    # Chapter 2 (index 1) question 7 — LIFO value of units issued on 18 August; ans $8290
    (1, 7): '''
<p style="margin-bottom:10px">The following information relates to the receipts and issues of materials at S Co for the month of August:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Date</th>
    <th>Units received</th>
    <th>Units issued</th>
  </tr>
  <tr>
    <td style="text-align:left">3 August</td>
    <td>400 @ $17 each</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">5 August</td>
    <td>250 @ $18 each</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">12 August</td>
    <td>&nbsp;</td>
    <td>120</td>
  </tr>
  <tr>
    <td style="text-align:left">18 August</td>
    <td>&nbsp;</td>
    <td>480</td>
  </tr>
  <tr>
    <td style="text-align:left">25 August</td>
    <td>275 @ $16 each</td>
    <td>&nbsp;</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the value of the units issued on 18 August using the LIFO method of inventory valuation? (Write your answer using numbers and a decimal point if needed. Do not include any symbols or commas.) (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">8,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">8,290</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">8,410</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">8,500</span></div>
''',
    # Chapter 7 (index 6) question 4 — joint costs apportioned to product K (sales value method); ans $12000
    (6, 4): '''<p style="margin-bottom:10px">An organisation operates a process that creates two joint products (J and K). Last month, joint costs of $60,000 were incurred and the organisation apportions these to the joint products using the sales value method. Data relating to last month was as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Product</th>
    <th>Production litres</th>
    <th>Sales litres</th>
    <th>Selling price per litre</th>
  </tr>
  <tr>
    <td style="text-align:left">J</td>
    <td>10,000</td>
    <td>9,000</td>
    <td>$2</td>
  </tr>
  <tr>
    <td style="text-align:left">K</td>
    <td>5,000</td>
    <td>6,000</td>
    <td>$1</td>
  </tr>
</table>
<p style="margin-bottom:10px">4. What was the apportionment of joint costs to product K for last month? (Answer in $)</p>''',
    # Chapter 21 (index 20) question 8 — pie chart, revenue from Africa; ans A ($150 million)
    (20, 8): '''
<p style="margin-bottom:10px">Total revenues for a company for the most recent financial year were $1,000 million.</p>
<p style="margin-bottom:10px">These have been presented in the following pie chart, analysed by geographic region:</p>
<img class="fig" data-src="1947cf85cf0b3e6d.png" alt="Pie chart of revenue by geographic region" style="max-width:60%">
<p style="margin-bottom:10px">The angle of the section relating to Africa is 54 degrees.</p>
<p style="margin-bottom:10px">What was the revenue from Africa?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$150 million</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$300 million</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$540 million</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$600 million</span></div>
''',
    # Chapter 4 (index 3) question 4 — overtime premium; ans B [overridden wrongly — removed, raw_questions.json is correct]
    # (3, 4): REMOVED — was incorrectly containing Ch5 Q4 content; raw_questions.json has the correct "overtime premium" question

    # Chapter 4 (index 3) question 5 — premium bonus system; amount payable to employee X; ans 455
    (3, 5): '''
<p style="margin-bottom:10px">A company operates a premium bonus system by which employees receive a bonus of 75% of the time saved compared with a standard time allowance (at the normal hourly rate). Details relating to employee X are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Hours</th>
  </tr>
  <tr>
    <td style="text-align:left">Actual hours worked</td>
    <td>42</td>
  </tr>
  <tr>
    <td style="text-align:left">Hourly rate of pay</td>
    <td>$10</td>
  </tr>
  <tr>
    <td style="text-align:left">Output achieved</td>
    <td>400 units of product Y</td>
  </tr>
  <tr>
    <td style="text-align:left">Standard time allowed (per unit of Y)</td>
    <td>7 minutes</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the total amount payable to employee X? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$420</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$435</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$455</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$470</span></div>
''',
    # Chapter 18 (index 17) question 18 — budgeted raw material purchases for M2; ans 58200
    (17, 18): '''
<p style="margin-bottom:10px">A company manufactures a single product. Budgeted production (in units) for the first three months (M1, M2 and M3) of next year is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Month</th>
    <th>M1</th>
    <th>M2</th>
    <th>M3</th>
  </tr>
  <tr>
    <td style="text-align:left">Budgeted production (units)</td>
    <td>4,000</td>
    <td>5,000</td>
    <td>3,500</td>
  </tr>
</table>
<p style="margin-bottom:10px">Each unit of production uses 3 kg of raw material costing $4 per kg.</p>
<p style="margin-bottom:10px">The budgeted raw material inventory at the end of each month is to be 10% of the following month's production.</p>
<p style="margin-bottom:10px">What are the budgeted raw material purchases for month M2 next year? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$57,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$58,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$58,200</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$59,200</span></div>
''',
    # Chapter 8 (index 7) question 21 — flexible budget cost classification; ans C
    # PDF p73: costs per unit at two activity levels (10,000 and 15,000 units). Replaced wrong Q_OVERRIDE.
    (7, 21): '''
<p style="margin-bottom:10px">A company has prepared flexible budgets at two activity levels. The costs per unit of three costs are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Activity level (units)</th>
    <th>10,000</th>
    <th>15,000</th>
  </tr>
  <tr>
    <td style="text-align:left">X</td>
    <td>$3.0 per unit</td>
    <td>$2.0 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">Y</td>
    <td>$1.0 per unit</td>
    <td>$1.0 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">Z</td>
    <td>$3.5 per unit</td>
    <td>$3.0 per unit</td>
  </tr>
</table>
<p style="margin-bottom:10px">All three costs behave in a linear manner with respect to activity.</p>
<p style="margin-bottom:10px">21. How should each of these costs be classified?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>X</th>
    <th>Y</th>
    <th>Z</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>Variable</td>
    <td>Fixed</td>
    <td>Semi-variable</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Variable</td>
    <td>Fixed</td>
    <td>Variable</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">Fixed</td>
    <td class="green-cell">Variable</td>
    <td class="green-cell">Semi-variable</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>Fixed</td>
    <td>Variable</td>
    <td>Fixed</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">X Variable, Y Fixed, Z Semi-variable</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">X Variable, Y Fixed, Z Variable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">X Fixed, Y Variable, Z Semi-variable</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">X Fixed, Y Variable, Z Fixed</span></div>
''',
    # Chapter 23 (index 22) question 38 — actual contribution; ans 22000
    (22, 38): '''
<p style="margin-bottom:10px">A company uses marginal costing. Last month the budgeted contribution was $20,000 and the only variances that occurred were as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$3,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution</td>
    <td>$5,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead expenditure</td>
    <td>$1,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the actual contribution for last month? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$22,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$23,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$21,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$17,000</span></div>
''',
    # Chapter 8 (index 7) question 19 — flexed production cost at 85% capacity; ans 13680
    # PDF p72: semi-variable cost, high-low method. Replaced wrong Q_OVERRIDE with correct PDF data.
    (7, 19): '''
<p style="margin-bottom:10px">ABC has a manufacturing capacity of 10,000 units. The flexed production cost budget of the company, which is a semi-variable cost, is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Capacity</th>
    <th>40%</th>
    <th>100%</th>
  </tr>
  <tr>
    <td style="text-align:left">Total production costs</td>
    <td>$9,360</td>
    <td>$15,120</td>
  </tr>
</table>
<p style="margin-bottom:10px">19. What is the budgeted total production cost if the company operates at 85% capacity? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$13,680</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$14,280</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$14,880</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$15,120</span></div>
''',
    # Chapter 19 (index 18) question 8 — flexible budget for total manufacturing costs; ans 260000
    (18, 8): '''
<p style="margin-bottom:10px">A company operates a flexible budgeting system. The following information relates to the manufacture of a single product:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Per unit</th>
  </tr>
  <tr>
    <td style="text-align:left">Direct materials</td>
    <td>$10</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour</td>
    <td>$2</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable overheads</td>
    <td>$2</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overheads</td>
    <td>$250,000 per period</td>
  </tr>
</table>
<p style="margin-bottom:10px">The budgeted sales for next month are 9,000 units. The opening inventory is 1,000 units and the closing inventory is 2,000 units.</p>
<p style="margin-bottom:10px">What is the flexible budget for total manufacturing costs for next month?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$260,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$252,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$277,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$325,000</span></div>
''',
    # Chapter 19 (index 18) question 14 — actual activity as % of fixed budget; ans 91
    (18, 14): '''<p style="margin-bottom:10px">A company uses flexed budgets. The fixed budget for last month was based on 100% activity and showed direct costs of $100,000. Last month's actual direct costs were compared with the flexed budget to show the following:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Actual</th>
    <th>Variance</th>
  </tr>
  <tr>
    <td style="text-align:left">Direct costs</td>
    <td>$93,600</td>
    <td>$2,600 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">14. What was the actual activity as a % of the fixed budget last month? (Answer in %)</p>''',
    # Chapter 19 (index 18) question 16 — cost classification: variable/semi-variable/fixed
    # PDF p142: flexed budgets at 10,000/15,000 units, costs per unit X/Y/Z. raw_questions.json figures are wrong.
    (18, 16): '''
<p style="margin-bottom:10px">A company has prepared flexed budgets at two activity levels. The cost per unit of three costs is given below. All three costs behave in a linear manner with respect to activity.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Activity level (units)</th>
    <th>10,000</th>
    <th>15,000</th>
  </tr>
  <tr>
    <td style="text-align:left">Cost X</td>
    <td>$3.0 per unit</td>
    <td>$2.0 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">Cost Y</td>
    <td>$1.0 per unit</td>
    <td>$1.0 per unit</td>
  </tr>
  <tr>
    <td style="text-align:left">Cost Z</td>
    <td>$3.5 per unit</td>
    <td>$3.0 per unit</td>
  </tr>
</table>
<p style="margin-bottom:10px">16. Is each of the costs variable, semi-variable or fixed?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>X</th>
    <th>Y</th>
    <th>Z</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>Variable</td>
    <td>Fixed</td>
    <td>Semi-variable</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Variable</td>
    <td>Fixed</td>
    <td>Variable</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">Fixed</td>
    <td class="green-cell">Variable</td>
    <td class="green-cell">Semi-variable</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>Fixed</td>
    <td>Variable</td>
    <td>Fixed</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">X Variable, Y Fixed, Z Semi-variable</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">X Variable, Y Fixed, Z Variable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">X Fixed, Y Variable, Z Semi-variable</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">X Fixed, Y Variable, Z Fixed</span></div>
''',
    # Chapter 19 (index 18) question 21 — materials/labour/overheads variances; which are true
    # Chapter 19 (index 18) question 21 — materials/labour/overheads variances; which are true
    (18, 21): '''
<p style="margin-bottom:10px">The following extract is available for the 12-month budget period just ended 30 September 20X7.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Fixed budget for 25,000 units</th>
    <th>Actual results for 24,000 units</th>
  </tr>
  <tr>
    <td style="text-align:left">Variable materials cost</td>
    <td>$62,500</td>
    <td>$61,485</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable labour cost</td>
    <td>$112,500</td>
    <td>$109,450</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overheads</td>
    <td>$12,500</td>
    <td>$11,600</td>
  </tr>
</table>
<p style="margin-bottom:10px">The actual production volume for the period was 24,000.</p>
<p style="margin-bottom:10px">21. Which of the following statements relating to the materials, labour and production overheads variances are true?</p>
<div class="numitem"><span class="numitem-k">1</span><span>The variable materials cost variance is $1,485 adverse</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>The variable labour cost variance is $1,450 adverse</span></div>
<div class="numitem"><span class="numitem-k">3</span><span>The fixed production overheads variance is $900 adverse</span></div>
<p style="margin-bottom:10px">Which statements are correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1 and 2 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">1 and 3 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2 and 3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">1, 2 and 3</span></div>
''',

    # Chapter 19 (index 18) question 23 — significant variances; ans CD
    # Chapter 19 (index 18) question 23 — significant variances; ans C (materials) and D (fixed OH)
    (18, 23): '''
<p style="margin-bottom:10px">The following information relates to the flexed budget and actual results for Madlin Co for 20X8.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Flexed budget – 4,500 units</th>
    <th>Actual results – 4,500 units</th>
  </tr>
  <tr>
    <td style="text-align:left">Materials cost</td>
    <td>$27,000</td>
    <td>$28,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Labour cost</td>
    <td>$22,500</td>
    <td>$21,980</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable production overheads</td>
    <td>$18,000</td>
    <td>$18,960</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overheads</td>
    <td>$7,200</td>
    <td>$7,650</td>
  </tr>
  <tr>
    <td style="text-align:left">Total production cost</td>
    <td>$74,700</td>
    <td>$76,790</td>
  </tr>
</table>
<p style="margin-bottom:10px">Madlin Co considers variances which are more than 5% of flexed budgeted costs to be significant.</p>
<p style="margin-bottom:10px">23. Which TWO of Madlin Co's variances in 20X8 are significant?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Materials cost variance</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Labour cost variance</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Variable production overhead variance</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Fixed production overheads</span></div>
''',

    # Chapter 26 (index 25) question 16 — controllable ROI; ans A (15%)
    (25, 16): '''
<p style="margin-bottom:10px">The results for a division are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales</td>
    <td>24,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct costs</td>
    <td>(10,000)</td>
  </tr>
  <tr>
    <td style="text-align:left">Contribution</td>
    <td>14,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Allocated costs (directly relating to the division)</td>
    <td>(2,000)</td>
  </tr>
  <tr>
    <td style="text-align:left">Apportioned head office costs</td>
    <td>(1,000)</td>
  </tr>
  <tr>
    <td style="text-align:left">Divisional profits</td>
    <td>11,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">$80,000 capital employed is controllable by the division.</p>
<p style="margin-bottom:10px">16. What is the controllable return on investment for the division for the period (to the nearest %)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">15%</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">18%</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">14%</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">16%</span></div>
''',

    # Chapter 17 (index 16) question 7 — which project to undertake; ans B
    (16, 7): '''
<p style="margin-bottom:10px">An organisation has three investment opportunities, A, B and C. The following data is available:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Project</th>
    <th>Cost</th>
    <th>Net present value</th>
    <th>Internal rate of return</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>$100,000</td>
    <td>$10,000</td>
    <td>12%</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>$150,000</td>
    <td>$15,000</td>
    <td>14%</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td>$200,000</td>
    <td>$18,000</td>
    <td>16%</td>
  </tr>
</table>
<p style="margin-bottom:10px">The organisation has a cost of capital of 10% and can only afford to undertake one project.</p>
<p style="margin-bottom:10px">7. Which of the projects should the organisation undertake?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Project A</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Project B</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Project C</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Any of the projects</span></div>
''',
    # Chapter 17 (index 16) question 5 — payback period; ans C
    (16, 5): '''
<p style="margin-bottom:10px">Details of a new machine are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>&nbsp;</th>
  </tr>
  <tr>
    <td style="text-align:left">Capital cost</td>
    <td>$120,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Expected operating life</td>
    <td>Five years</td>
  </tr>
  <tr>
    <td style="text-align:left">Expected scrap value at the end of five years</td>
    <td>$20,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Annual depreciation</td>
    <td>$20,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Expected annual profits from operations</td>
    <td>$40,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">5. What is the payback period?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">3.0 years</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">2.5 years</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2.0 years</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">1.7 years</span></div>
''',
    # Chapter 4 (index 3) question 5 — premium bonus system; total pay for employee X; ans 455
        # Chapter 4 (index 3) question 5 — premium bonus system; bonus payable to employee X; ans A
    (3, 5): '''
<p style="margin-bottom:10px">A company operates a premium bonus system by which employees receive a bonus of 75% of the time saved compared with a standard time allowance (at the normal hourly rate). Details relating to employee X are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Hours</th>
  </tr>
  <tr>
    <td style="text-align:left">Actual hours worked</td>
    <td>42</td>
  </tr>
  <tr>
    <td style="text-align:left">Hourly rate of pay</td>
    <td>$10</td>
  </tr>
  <tr>
    <td style="text-align:left">Output achieved</td>
    <td>400 units of product Y</td>
  </tr>
  <tr>
    <td style="text-align:left">Standard time allowed (per unit of Y)</td>
    <td>7 minutes</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the bonus payable to employee X (to the nearest $)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$35</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$47</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$70</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$77</span></div>
''',
    # Chapter 18 (index 17) question 18 — budgeted raw material purchases for month M2; ans 58200
    (17, 18): '''
<p style="margin-bottom:10px">A company manufactures a single product. Budgeted production (in units) for the first three months (M1, M2 and M3) of next year is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Month</th>
    <th>M1</th>
    <th>M2</th>
    <th>M3</th>
  </tr>
  <tr>
    <td style="text-align:left">Budgeted production (units)</td>
    <td>4,000</td>
    <td>5,000</td>
    <td>3,500</td>
  </tr>
</table>
<p style="margin-bottom:10px">Each unit of production uses 3 kg of raw material costing $4 per kg. The budgeted raw material inventory at the end of each month is to be 10% of the following month's production.</p>
<p style="margin-bottom:10px">What are the budgeted raw material purchases for month M2 next year? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$56,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$57,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$58,200</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$59,500</span></div>
''',
    # Chapter 23 (index 22) question 38 — actual contribution; ans 22000
    (22, 38): '''
<p style="margin-bottom:10px">A company uses marginal costing. Last month the budgeted contribution was $20,000 and the only variances that occurred were as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$3,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution</td>
    <td>$5,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead expenditure</td>
    <td>$1,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the actual contribution for last month? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$22,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$23,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$17,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$16,000</span></div>
''',
    (7, 18): '''
<p style="margin-bottom:10px">Up to a given level of activity in each period the purchase price per unit of a raw material is constant. After that point a lower price per unit applies to further units purchased:</p>
<figure class="fig fig-image" style="max-width:640px"><img data-src="5c4434e410d35fe3.png" alt="Graph of total cost of raw materials"></figure>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Graph A</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Graph B</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Graph C</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Graph D</span></div>
''',
    # Chapter 13 (index 12) question 4 — multiplicative time series sales forecast for Q3 20X7; ans C (517)
    (12, 4): '''
<p style="margin-bottom:10px">A company uses a multiplicative time series model to forecast sales. The trend in sales is linear and is described by the equation:</p>
<p style="margin-bottom:10px">Trend = 400 + 10T</p>
<p style="margin-bottom:10px">where T = 1 denotes the first quarter of 20X6, T = 2 denotes the second quarter of 20X6, etc.</p>
<p style="margin-bottom:10px">The average seasonal variations are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Quarter</th>
    <th>1</th>
    <th>2</th>
    <th>3</th>
    <th>4</th>
  </tr>
  <tr>
    <td style="text-align:left">% Variation</td>
    <td>-30%</td>
    <td>+40%</td>
    <td>+10%</td>
    <td>-20%</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the sales forecast for the third quarter of 20X7? (Answer in units)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">423 units</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">480 units</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">517 units</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">3,157 units</span></div>
''',
    # Chapter 22 (index 21) question 3 — expected sales volume using probabilities; ans 55000
    # Chapter 22 (index 21) question 1 — mean value of credit note; ans C ($116.17)
    (21, 1): '''
<p style="margin-bottom:10px">A company issued credit notes last month with the following distribution.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Value to the nearest $</th>
    <th>Number of observations</th>
  </tr>
  <tr>
    <td style="text-align:left">0 – 49</td>
    <td>6</td>
  </tr>
  <tr>
    <td style="text-align:left">50 – 99</td>
    <td>8</td>
  </tr>
  <tr>
    <td style="text-align:left">100 – 199</td>
    <td>6</td>
  </tr>
  <tr>
    <td style="text-align:left">200 – 299</td>
    <td>3</td>
  </tr>
  <tr>
    <td style="text-align:left">300 – 499</td>
    <td>1</td>
  </tr>
</table>
<p style="margin-bottom:10px">1. What is the mean value of a credit note?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$114.08</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$114.58</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$116.17</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$116.67</span></div>
''',
    (21, 3): '''
<p style="margin-bottom:10px">A company is considering the introduction of a new product. The following data has been collected by market research, relating to sales volume in the first year:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Sales volume (units)</th>
    <th>Probability</th>
  </tr>
  <tr>
    <td style="text-align:left">30,000</td>
    <td>10%</td>
  </tr>
  <tr>
    <td style="text-align:left">40,000</td>
    <td>30%</td>
  </tr>
  <tr>
    <td style="text-align:left">60,000</td>
    <td>40%</td>
  </tr>
  <tr>
    <td style="text-align:left">80,000</td>
    <td>20%</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the expected volume of sales in the first year? (Answer in units)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">45,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">50,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">55,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">60,000</span></div>
''',
    # Chapter 23 (index 22) question 33 — original budgeted profit; ans 140000
    (22, 33): '''
<p style="margin-bottom:10px">A company has recorded the following variances for a period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume variance</td>
    <td>$25,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price variance</td>
    <td>$5,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Total cost variance</td>
    <td>$12,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">Standard profit for the actual level of sales was $115,000.</p>
<p style="margin-bottom:10px">What was the original budgeted profit for the period? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$115,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$90,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$112,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$140,000</span></div>
''',
    # Chapter 8 (index 7) question 5 — which TWO cost types are semi-variable; ans AC
    (7, 5): '''
<p style="margin-bottom:10px">A manufacturing company has four types of cost (identified as T1, T2, T3 and T4).</p>
<p style="margin-bottom:10px">The total cost for each type at two different production levels is:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost type</th>
    <th>Total cost for 125 units</th>
    <th>Total cost for 180 units</th>
  </tr>
  <tr>
    <td style="text-align:left">T1</td>
    <td>$1,000</td>
    <td>$1,260</td>
  </tr>
  <tr>
    <td style="text-align:left">T2</td>
    <td>$1,750</td>
    <td>$2,520</td>
  </tr>
  <tr>
    <td style="text-align:left">T3</td>
    <td>$2,475</td>
    <td>$2,826</td>
  </tr>
  <tr>
    <td style="text-align:left">T4</td>
    <td>$3,225</td>
    <td>$4,644</td>
  </tr>
</table>
<p style="margin-bottom:10px">Which TWO cost types would be classified as semi-variable?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">T1 and T3 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">T1 and T4 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">T2 and T3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">T3 and T4 only</span></div>
''',
    # Chapter 23 (index 22) question 36 — actual contribution from variances; ans 8500
    (22, 36): '''
<p style="margin-bottom:10px">A company uses standard marginal costing. Last month the standard contribution on actual sales was $10,000 and the following variances arose:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Total variable costs variance</td>
    <td>$2,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price variance</td>
    <td>$500 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume variance</td>
    <td>$1,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the actual contribution for last month? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$11,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$8,500</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$12,500</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$9,500</span></div>
''',
    # Chapter 23 (index 22) question 23 — sales price variance; ans C ($5,200 F)
    (22, 23): '''
<p style="margin-bottom:10px">The following data is available for product X for a period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Budget</th>
    <th>Actual</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales units</td>
    <td>5,000</td>
    <td>5,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales revenue</td>
    <td>$50,000</td>
    <td>$57,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Manufacturing cost</td>
    <td>$30,000</td>
    <td>$31,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Profit</td>
    <td>$20,000</td>
    <td>$26,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the sales price variance?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$5,200 adverse</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$5,000 favourable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$5,200 favourable</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$7,200 favourable</span></div>
''',
    # Chapter 19 (index 18) question 18 — flexed budget profit at 6,000 units; ans 55000
    (18, 18): '''
<p style="margin-bottom:10px">Budgeted costs and revenues for an output level of 4,000 units are given below. It is known that after an output level of 5,000 units there is a step up in fixed costs of $1,000.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>$ per unit</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$30</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable cost</td>
    <td>$18</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed cost</td>
    <td>$4</td>
  </tr>
  <tr>
    <td style="text-align:left">Profit</td>
    <td>$8</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the flexed budget profit at an output level of 6,000 units? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$49,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$52,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$55,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$72,000</span></div>
''',
    # Chapter 8 (index 7) question 6 — total cost graph with retrospective price discount; ans A (Graph A)
    # Chapter 23 (index 22) question 17 — sales price and sales volume variances; ans A
    (22, 17): '''
<p style="margin-bottom:10px">Last month a company's budgeted sales were 5,000 units. The standard selling price was $6 per unit with a standard contribution of $0.60 for every $1 of sales.</p>
<p style="margin-bottom:10px">Actual sales were 4,650 units with total revenue of $30,225.</p>
<p style="margin-bottom:10px">What were the favourable sales price and adverse sales volume contribution variances?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Sales price variance ($)</th>
    <th>Sales volume contribution variance ($)</th>
  </tr>
  <tr class="opt-row" data-k="A">
    <td style="text-align:left">A</td>
    <td>2,325</td>
    <td>1,260</td>
  </tr>
  <tr class="opt-row" data-k="B">
    <td style="text-align:left">B</td>
    <td>2,500</td>
    <td>1,260</td>
  </tr>
  <tr class="opt-row" data-k="C">
    <td style="text-align:left">C</td>
    <td>2,325</td>
    <td>2,100</td>
  </tr>
  <tr class="opt-row" data-k="D">
    <td style="text-align:left">D</td>
    <td>2,500</td>
    <td>2,100</td>
  </tr>
</table>
''',
    # Chapter 22 (index 21) question 1 — mean value of credit note; ans 94
    # Chapter 23 (index 22) question 15 — fixed production overhead capacity variance; ans B
    # Chapter 23 (index 22) question 14 — sales price and sales volume contribution variances; ans A
    (22, 14): '''
<p style="margin-bottom:10px">A company's budgeted sales for last month were 10,000 units with a standard selling price of $20 per unit and a contribution of $0.40 for every $1 of revenue. Last month actual sales of 10,500 units with total revenue of $204,750 were achieved.</p>
<p style="margin-bottom:10px">14. What were the sales price and sales volume contribution variances?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Sales price variance ($)</th>
    <th>Sales volume contribution variance ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>5,250 adverse</td>
    <td class="green-cell">4,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>5,250 adverse</td>
    <td>4,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td>5,000 adverse</td>
    <td>4,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>5,000 adverse</td>
    <td>4,000 adverse</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Sales price $5,250 adverse; Sales volume contribution $4,000 favourable</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Sales price $5,250 adverse; Sales volume contribution $4,000 adverse</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Sales price $5,000 adverse; Sales volume contribution $4,000 favourable</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Sales price $5,000 adverse; Sales volume contribution $4,000 adverse</span></div>
''',
    (22, 15): '''
<p style="margin-bottom:10px">A company uses standard absorption costing. The standard fixed production overhead rate is $15 per hour.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Hours</th>
  </tr>
  <tr>
    <td style="text-align:left">Actual hours worked</td>
    <td>5,500</td>
  </tr>
  <tr>
    <td style="text-align:left">Budgeted hours</td>
    <td>5,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Standard hours for actual production</td>
    <td>4,800</td>
  </tr>
</table>
<p style="margin-bottom:10px">What was the fixed production overhead capacity variance?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$7,500 adverse</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$7,500 favourable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$10,500 adverse</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$10,500 favourable</span></div>
''',
    # Chapter 23 (index 22) question 40 — valid combination of variances; ans A
    (22, 40): '''
<p style="margin-bottom:10px">A company uses absorption costing. Actual profit last period was $25,000, which was $5,000 less than budgeted profit. The standard profit on actual sales for the period was $15,000. Only three variances occurred in the period: a sales volume profit variance, a sales price variance and a direct material price variance.</p>
<p style="margin-bottom:10px">Which of the following is a valid combination of the three variances?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Sales volume profit variance</th>
    <th>Sales price variance</th>
    <th>Direct material price variance</th>
  </tr>
  <tr class="opt-row" data-k="A">
    <td style="text-align:left">A</td>
    <td>$15,000 A</td>
    <td>$2,000 F</td>
    <td>$8,000 F</td>
  </tr>
  <tr class="opt-row" data-k="B">
    <td style="text-align:left">B</td>
    <td>$5,000 A</td>
    <td>$2,000 A</td>
    <td>$2,000 F</td>
  </tr>
  <tr class="opt-row" data-k="C">
    <td style="text-align:left">C</td>
    <td>$15,000 A</td>
    <td>$2,000 A</td>
    <td>$8,000 A</td>
  </tr>
  <tr class="opt-row" data-k="D">
    <td style="text-align:left">D</td>
    <td>$5,000 A</td>
    <td>$5,000 F</td>
    <td>$5,000 A</td>
  </tr>
</table>
''',
    # Chapter 14 (index 13) question 4 — variable overhead cost per unit (high-low with inflation); ans 5.38
    (13, 4): '''
<p style="margin-bottom:10px">The following information relates to a company's semi-variable production overheads:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Output (units)</th>
    <th>Overhead ($)</th>
    <th>Relevant price index</th>
  </tr>
  <tr>
    <td style="text-align:left">20X2</td>
    <td>1,000</td>
    <td>12,000</td>
    <td>130</td>
  </tr>
  <tr>
    <td style="text-align:left">20X3</td>
    <td>1,200</td>
    <td>14,000</td>
    <td>140</td>
  </tr>
</table>
<p style="margin-bottom:10px">The variable cost per unit is constant. Using the high-low method, what is the variable overhead cost per unit expressed in 20X3 prices?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$5.00</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$5.38</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$10.00</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$11.67</span></div>
''',
    # Chapter 8 (index 7) question 24 — production vs non-production cost classification
    (7, 24): '''
<p style="margin-bottom:10px">Identify whether the following costs would be classified as production or non-production costs:</p>
<table class="fixed-table tf-table" data-key="NPNP">
  <tr>
    <th style="text-align:left">Cost</th>
    <th>Production</th>
    <th>Non-production</th>
  </tr>
  <tr>
    <td style="text-align:left">Administration</td>
    <td class="tf-cell" data-stmt="P">&nbsp;</td>
    <td class="tf-cell" data-stmt="N">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour</td>
    <td class="tf-cell" data-stmt="P">&nbsp;</td>
    <td class="tf-cell" data-stmt="N">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Distribution costs</td>
    <td class="tf-cell" data-stmt="P">&nbsp;</td>
    <td class="tf-cell" data-stmt="N">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Factory rent</td>
    <td class="tf-cell" data-stmt="P">&nbsp;</td>
    <td class="tf-cell" data-stmt="N">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 18 (index 17) question 17 — budgeted raw material purchases quantity; ans 108500
    (17, 17): '''
<p style="margin-bottom:10px">A company manufactures and sells one product which requires 5 kg of raw material in its manufacture. The budgeted data relating to the next period are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Units</th>
    <th>kg</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales</td>
    <td>21,000</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Opening inventory of finished goods</td>
    <td>3,500</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Closing inventory of finished goods</td>
    <td>5,000</td>
    <td>&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Opening inventory of raw materials</td>
    <td>&nbsp;</td>
    <td>50,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Closing inventory of raw materials</td>
    <td>&nbsp;</td>
    <td>46,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the quantity of budgeted raw material purchases for the next period? (Answer in kg)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">105,000 kg</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">108,500 kg</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">112,500 kg</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">116,000 kg</span></div>
''',
    # Chapter 9 (index 8) question 12 — batch costing cost per unit of component A; ans 4.76
    (8, 12): '''
<p style="margin-bottom:10px">Engineering Co uses batch costing to calculate the cost of its products. Component A is produced in batches of 500 units. The following costs have been estimated for a batch:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost element</th>
    <th>Details</th>
  </tr>
  <tr>
    <td style="text-align:left">Direct materials</td>
    <td>$50 per 25 units of component A</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour</td>
    <td>60 hours at $15 per hour</td>
  </tr>
  <tr>
    <td style="text-align:left">General fixed overheads</td>
    <td>$2,400 per period during which 300 labour hours are budgeted to be worked</td>
  </tr>
</table>
<p style="margin-bottom:10px">12. What is the cost per unit of component A using batch costing?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$4.76</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$8.60</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$3.80</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$5.26</span></div>
''',
    # Chapter 4 (index 3) question 15 — which TWO labour costs in transaction (3) of wages control; ans CD
    (3, 15): '''
<p style="margin-bottom:10px">A wages control account is shown below:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Wages control account</th>
    <th>&nbsp;</th>
  </tr>
  <tr>
    <td style="text-align:left">Dr</td>
    <td>Cr</td>
  </tr>
  <tr>
    <td style="text-align:left">(1) Bank</td>
    <td>(2) Work-in-progress control</td>
  </tr>
  <tr>
    <td style="text-align:left">$X</td>
    <td>$X</td>
  </tr>
  <tr>
    <td style="text-align:left">&nbsp;</td>
    <td>(3) Production overheads account</td>
  </tr>
  <tr>
    <td style="text-align:left">&nbsp;</td>
    <td>$X</td>
  </tr>
</table>
<p style="margin-bottom:10px">15. Which TWO of the following labour costs would be included in transaction (3)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Direct labour</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Overtime</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Idle time</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Sick pay – direct labour</span></div>
''',
    # Chapter 23 (index 22) question 24 — sales volume profit variance; ans 800 F
    (22, 24): '''
<p style="margin-bottom:10px">The following data is available for product X for a period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Budget</th>
    <th>Actual</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales units</td>
    <td>5,000</td>
    <td>5,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales revenue</td>
    <td>$50,000</td>
    <td>$57,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Manufacturing cost</td>
    <td>$30,000</td>
    <td>$31,200</td>
  </tr>
  <tr>
    <td style="text-align:left">Profit</td>
    <td>$20,000</td>
    <td>$26,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the sales volume profit variance?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$800 favourable</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$1,000 favourable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$6,000 favourable</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$7,200 adverse</span></div>
''',
    # Chapter 21 (index 20) question 6 — pie chart angle for Market 3; ans 90 degrees
    (20, 6): '''
<p style="margin-bottom:10px">A company's sales in the last year in its three different markets were as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Market</th>
    <th>Sales ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">Market 1</td>
    <td>75,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Market 2</td>
    <td>60,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Market 3</td>
    <td>45,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Total</td>
    <td>180,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">6. In a pie chart representing the proportion of sales made by each region, what would be the angle of the section representing Market 3 (to the nearest whole degree)? (Answer in degrees)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">75 degrees</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">80 degrees</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">90 degrees</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">100 degrees</span></div>
''',
    # Chapter 3 (index 2) question 3 — reorder level to prevent stock outs; ans 7800
    (2, 3): '''
<p style="margin-bottom:10px">Data relating to a particular stores item are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Value</th>
  </tr>
  <tr>
    <td style="text-align:left">Average daily usage</td>
    <td>400 units</td>
  </tr>
  <tr>
    <td style="text-align:left">Maximum daily usage</td>
    <td>520 units</td>
  </tr>
  <tr>
    <td style="text-align:left">Minimum daily usage</td>
    <td>180 units</td>
  </tr>
  <tr>
    <td style="text-align:left">Lead time for replenishment of inventory</td>
    <td>10 to 15 days</td>
  </tr>
  <tr>
    <td style="text-align:left">Reorder quantity</td>
    <td>8,000 units</td>
  </tr>
</table>
<p style="margin-bottom:10px">What reorder level (in units) will prevent stock outs? (Answer in units)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">5,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">6,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">7,800</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">8,000</span></div>
''',
    # Chapter 7 (index 6) question 9 — abnormal loss or gain in processes F and G
    (6, 9): '''
<p style="margin-bottom:10px">Information relating to two processes (F and G) was as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Process</th>
    <th>Normal loss as % of input</th>
    <th>Input (litres)</th>
    <th>Output (litres)</th>
  </tr>
  <tr>
    <td style="text-align:left">F</td>
    <td>8%</td>
    <td>65,000</td>
    <td>58,900</td>
  </tr>
  <tr>
    <td style="text-align:left">G</td>
    <td>5%</td>
    <td>37,500</td>
    <td>35,700</td>
  </tr>
</table>
<p style="margin-bottom:10px">9. For each process, was there an abnormal loss or an abnormal gain?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Process F</th>
    <th>Process G</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td class="green-cell">Abnormal Loss</td>
    <td>Abnormal Gain</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Abnormal Gain</td>
    <td class="green-cell">Abnormal Gain</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">Abnormal Loss</td>
    <td class="green-cell">Abnormal Gain</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>Abnormal Gain</td>
    <td>Abnormal Loss</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">A: Abnormal Loss / Abnormal Gain</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">B: Abnormal Gain / Abnormal Gain</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">C: Abnormal Loss / Abnormal Gain</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">D: Abnormal Gain / Abnormal Loss</span></div>
''',
    # Chapter 10 (index 9) question 9 — economies of scale in product life cycle; ans B (Growth)
    (9, 9): '''
<p style="margin-bottom:10px">9. A company starts to benefit from economies of scale during which stage of the product life cycle?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Introduction</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Growth</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Maturity</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Decline</span></div>
''',
    # Chapter 23 (index 22) question 45 — actual contribution from flexed budget; ans 213000
    # Chapter 23 (index 22) question 44 — total variable cost variance; ans A ($9,000 adverse)
    (22, 44): '''
<p style="margin-bottom:10px">A company uses standard marginal costing. Its budgeted contribution for the last month was $20,000. The actual contribution for the month was $15,000, and the following variances have been calculated:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution variance</td>
    <td>$5,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price variance</td>
    <td>$9,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead expenditure variance</td>
    <td>$3,000 favourable</td>
  </tr>
</table>
<p style="margin-bottom:10px">44. What was the total variable cost variance?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$9,000 adverse</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$9,000 favourable</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$12,000 adverse</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$12,000 favourable</span></div>
''',
    (22, 45): '''
<p style="margin-bottom:10px">The following variances occurred last period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales volume contribution</td>
    <td>$20,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$5,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Total variable cost</td>
    <td>$18,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed cost expenditure</td>
    <td>$12,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">If the flexed budget contribution was $200,000, what was the actual contribution? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$215,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$195,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$213,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$230,000</span></div>
''',
    # Chapter 18 (index 17) question 8 — budgeted purchases amount; ans 410000
    (17, 8): '''
<p style="margin-bottom:10px">A retailer forecasts the following data for the coming period:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales</td>
    <td>500,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Opening inventory</td>
    <td>40,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Closing inventory</td>
    <td>50,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Mark-up</td>
    <td>25%</td>
  </tr>
</table>
<p style="margin-bottom:10px">8. What amount should be budgeted for purchases? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$365,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$385,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$390,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$410,000</span></div>
''',
    # Chapter 12 (index 11) question 12 — linear function y = a + bx; what a, b, x, y represent
    (11, 12): '''
<p style="margin-bottom:10px">The equation of a straight line is called a linear function and can be written as: y = a + bx.</p>
<p style="margin-bottom:10px">12. What do the values a, b, x and y represent in the linear function y = a + bx?</p>
<table class="fixed-table tf-table" data-key="BAYX">
  <tr>
    <th style="text-align:left">Description</th>
    <th>a</th>
    <th>b</th>
    <th>x</th>
    <th>y</th>
  </tr>
  <tr>
    <td style="text-align:left">Gradient of the linear function</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="B">&nbsp;</td>
    <td class="tf-cell" data-stmt="X">&nbsp;</td>
    <td class="tf-cell" data-stmt="Y">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Intercept on the y-axis</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="B">&nbsp;</td>
    <td class="tf-cell" data-stmt="X">&nbsp;</td>
    <td class="tf-cell" data-stmt="Y">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Dependent variable</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="B">&nbsp;</td>
    <td class="tf-cell" data-stmt="X">&nbsp;</td>
    <td class="tf-cell" data-stmt="Y">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Independent variable</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="B">&nbsp;</td>
    <td class="tf-cell" data-stmt="X">&nbsp;</td>
    <td class="tf-cell" data-stmt="Y">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 7 (index 6) question 2 — abnormal loss or gain in processes A and B
    (6, 2): '''
<p style="margin-bottom:10px">Information relating to two processes (A and B) was as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Process</th>
    <th>Normal loss as % of input</th>
    <th>Input (litres)</th>
    <th>Output (litres)</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>5%</td>
    <td>55,000</td>
    <td>52,000</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>8%</td>
    <td>40,000</td>
    <td>37,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">2. For each process, was there an abnormal loss or an abnormal gain?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Process A</th>
    <th>Process B</th>
  </tr>
  <tr style="cursor:pointer" data-ans-row="C">
    <td style="text-align:left">A</td>
    <td>Abnormal Loss</td>
    <td>Abnormal Gain</td>
  </tr>
  <tr style="cursor:pointer" data-ans-row="B">
    <td style="text-align:left">B</td>
    <td>Abnormal Gain</td>
    <td>Abnormal Gain</td>
  </tr>
  <tr style="cursor:pointer;background:rgba(34,197,94,.08)" data-ans-row="C">
    <td style="text-align:left">C</td>
    <td class="green-cell" style="cursor:pointer">Abnormal Loss</td>
    <td class="green-cell" style="cursor:pointer">Abnormal Gain</td>
  </tr>
  <tr style="cursor:pointer" data-ans-row="D">
    <td style="text-align:left">D</td>
    <td>Abnormal Gain</td>
    <td>Abnormal Loss</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">A: Abnormal Loss / Abnormal Gain</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">B: Abnormal Gain / Abnormal Gain</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">C: Abnormal Loss / Abnormal Gain</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">D: Abnormal Gain / Abnormal Loss</span></div>
''',
    # Chapter 23 (index 22) question 18 — adverse sales volume profit variance; ans 1100
    (22, 18): '''
<p style="margin-bottom:10px">A company uses standard absorption costing. The following data relate to last month:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Standard</th>
    <th>Actual</th>
  </tr>
  <tr>
    <td style="text-align:left">Selling price per unit ($)</td>
    <td>50</td>
    <td>52</td>
  </tr>
  <tr>
    <td style="text-align:left">Total production cost per unit ($)</td>
    <td>39</td>
    <td>40</td>
  </tr>
</table>
<p style="margin-bottom:10px">Budgeted production and sales were 1,000 units. Actual production and sales were 900 units.</p>
<p style="margin-bottom:10px">18. What was the adverse sales volume profit variance last month?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$1,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$1,100</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$1,200</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$1,300</span></div>
''',
    # Chapter 26 (index 25) question 5 — effect on RI and ROI of new project; ans B (RI up, ROI down)
    (25, 5): '''
<p style="margin-bottom:10px">A division has a capital employed of $2,000,000 and earns an operating profit of $600,000. It is considering a project that will increase operating profit by $20,000 but would increase its capital employed by $80,000. A rate of 15% is used to compute interest on capital employed.</p>
<p style="margin-bottom:10px">5. What will be the effect on residual income and return on investment if the division accepts the project?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Residual income</th>
    <th>Return on investment</th>
  </tr>
  <tr class="opt-row" data-k="A">
    <td style="text-align:left">A</td>
    <td>Increase</td>
    <td>Increase</td>
  </tr>
  <tr class="opt-row" data-k="B">
    <td style="text-align:left">B</td>
    <td>Increase</td>
    <td>Decrease</td>
  </tr>
  <tr class="opt-row" data-k="C">
    <td style="text-align:left">C</td>
    <td>Decrease</td>
    <td>Increase</td>
  </tr>
  <tr class="opt-row" data-k="D">
    <td style="text-align:left">D</td>
    <td>Decrease</td>
    <td>Decrease</td>
  </tr>
</table>
''',
    # Chapter 23 (index 22) question 43 — budgeted profit from variances; ans 29000
    (22, 43): '''
<p style="margin-bottom:10px">A company's actual profit for a period was $27,000. The only variances for the period were:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Variance</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>$5,000 adverse</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead volume</td>
    <td>$3,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead capacity</td>
    <td>$4,000 favourable</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed overhead efficiency</td>
    <td>$4,000 adverse</td>
  </tr>
</table>
<p style="margin-bottom:10px">43. What was the budgeted profit for the period?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$25,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$26,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$28,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$29,000</span></div>
''',
    # Chapter 25 (index 24) question 9 — effect on capital gearing and current ratio; ans A (both increase)
    (24, 9): '''
<p style="margin-bottom:10px">A company borrows $10,000 repayable in five years' time and immediately uses the loan to repay its overdraft.</p>
<p style="margin-bottom:10px">9. What will be the effect on the company's capital gearing and current ratios?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Capital gearing</th>
    <th>Current ratio</th>
  </tr>
  <tr class="opt-row" data-k="A">
    <td style="text-align:left">A</td>
    <td>Increase</td>
    <td>Increase</td>
  </tr>
  <tr class="opt-row" data-k="B">
    <td style="text-align:left">B</td>
    <td>Increase</td>
    <td>Decrease</td>
  </tr>
  <tr class="opt-row" data-k="C">
    <td style="text-align:left">C</td>
    <td>Decrease</td>
    <td>Increase</td>
  </tr>
  <tr class="opt-row" data-k="D">
    <td style="text-align:left">D</td>
    <td>Decrease</td>
    <td>Decrease</td>
  </tr>
</table>
''',
    # Chapter 6 (index 5) question 10 — marginal cost of Product W; ans C (51)
    (5, 10): '''
<p style="margin-bottom:10px">The following information relates to Product W:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost element ($ per unit)</th>
    <th>Amount</th>
  </tr>
  <tr>
    <td style="text-align:left">Direct materials</td>
    <td>18</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct labour</td>
    <td>22</td>
  </tr>
  <tr>
    <td style="text-align:left">Direct expenses</td>
    <td>4</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable production overheads</td>
    <td>7</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production overheads</td>
    <td>12</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the marginal cost of a unit of Product W?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$40</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$44</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$51</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$63</span></div>
''',
    # Chapter 19 (index 18) question 5 — flexible budget manufacturing overheads at 60,000 machine hours; ans 530000
    (18, 5): '''
<p style="margin-bottom:10px">Beanie's master budget shows that the planned activity level for next year is expected to be 50,000 machine hours. At this level of activity, the following manufacturing overhead costs are expected:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost element</th>
    <th>$</th>
  </tr>
  <tr>
    <td style="text-align:left">Factory supervision</td>
    <td>300,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Machine supplies</td>
    <td>80,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Indirect materials</td>
    <td>70,000</td>
  </tr>
  <tr>
    <td style="text-align:left">Depreciation on factory building</td>
    <td>50,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">5. What total manufacturing overhead costs should be included in a flexible budget for a level of activity of 60,000 machine hours?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$504,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$530,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$540,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$600,000</span></div>
''',
    # Chapter 3 (index 2) question 2 — EOQ and holding cost effects of decrease in ordering cost; ans D
    (2, 2): '''
<p style="margin-bottom:10px">A company determines its order quantity for a raw material by using the Economic Order Quantity (EOQ) model.</p>
<p style="margin-bottom:10px">2. What would be the effects on the EOQ and the total annual holding cost of a decrease in the cost of ordering a batch of raw material?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>EOQ</th>
    <th>Total annual holding cost</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>Higher</td>
    <td>Lower</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Higher</td>
    <td>Higher</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td>Lower</td>
    <td>Higher</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td class="green-cell">Lower</td>
    <td class="green-cell">Lower</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">EOQ Higher, Holding cost Lower</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">EOQ Higher, Holding cost Higher</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">EOQ Lower, Holding cost Higher</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">EOQ Lower, Holding cost Lower</span></div>
''',
    # Chapter 2 (index 1) question 9 — materials control account: which entry records issue of direct materials to production; ans C (3)
    (1, 9): '''
<p style="margin-bottom:10px">A materials control account is shown below:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Dr</th>
    <th>&nbsp;</th>
    <th>Cr</th>
  </tr>
  <tr>
    <td style="text-align:left">(1) Work-in-progress control</td>
    <td>X</td>
    <td>(3) Work-in-progress control</td>
  </tr>
  <tr>
    <td style="text-align:left">(2) Payables</td>
    <td>X</td>
    <td>(4) Payables</td>
  </tr>
</table>
<p style="margin-bottom:10px">9. Which entry in the materials control account records the issue of direct materials to production from stores?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">2</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">3</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">4</span></div>
''',
    # Chapter 8 (index 7) question 1 — cost behaviour diagram; which statement is consistent; ans A
    # Chapter 21 (index 20) question 4 — pie chart statements; ans B
    (20, 4): '''
<p style="margin-bottom:10px">The following statements relate to pie charts:</p>
<div class="numitem"><span class="numitem-k">1</span><span>They are a graphical representation of relative frequency of quantitative data</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>Comparisons can be made more accurately with pie charts than with bar charts</span></div>
<div class="numitem"><span class="numitem-k">3</span><span>The area of each segment is proportional to the percentage it represents</span></div>
<p style="margin-bottom:10px">Which statements are true?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1 and 2 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">1 and 3 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2 and 3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">1, 2 and 3</span></div>
''',
    # Chapter 21 (index 20) question 7 — revenue by product (stacked bar chart); ans B — effect on ROI and RI of new project (17% return); ans B (ROI down, RI up)
    (25, 14): '''
<p style="margin-bottom:10px">An investment centre earns a return on investment of 18% and a residual income of $300,000. The cost of capital is 15%. A new project offers a return on capital employed of 17%.</p>
<p style="margin-bottom:10px">14. If the new project were adopted, would the investment centre's return on investment and residual income increase or decrease?</p>
<table class="fixed-table tf-table" data-key="DI">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Increase</th>
    <th>Decrease</th>
  </tr>
  <tr>
    <td style="text-align:left">Return on investment</td>
    <td class="tf-cell" data-stmt="increase">&nbsp;</td>
    <td class="tf-cell" data-stmt="decrease">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Residual income</td>
    <td class="tf-cell" data-stmt="increase">&nbsp;</td>
    <td class="tf-cell" data-stmt="decrease">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 12 (index 11) question 1 — regression: value of "a" in line of best fit y = a + bx; ans C (2.33)
    # PDF p92: 11 pairs of data, Σx=440, Σy=330, Σx²=17,986, Σy²=10,366, Σxy=13,467. raw_questions.json missing the data line.
    (11, 1): '''
<p style="margin-bottom:10px">Regression analysis is being used to find the line of best fit (y = a + bx) from eleven pairs of data. The calculations have produced the following information:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Value</th>
  </tr>
  <tr>
    <td style="text-align:left">Σx</td>
    <td>440</td>
  </tr>
  <tr>
    <td style="text-align:left">Σy</td>
    <td>330</td>
  </tr>
  <tr>
    <td style="text-align:left">Σx²</td>
    <td>17,986</td>
  </tr>
  <tr>
    <td style="text-align:left">Σy²</td>
    <td>10,366</td>
  </tr>
  <tr>
    <td style="text-align:left">Σxy</td>
    <td>13,467</td>
  </tr>
</table>
<p style="margin-bottom:10px">1. What is the value of "a" in the equation for the line of best fit (to 2 decimal places)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">0.63</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">0.69</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2.33</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">5.33</span></div>
''',

    # Chapter 12 (index 11) question 2 — regression: value of "a" in total cost y = a + bx; ans B (8,796)
    # PDF p92-93: activity levels 300/360/400/320/280 units, costs $17,500/$19,500/$20,500/$18,500/$17,000
    (11, 2): '''
<p style="margin-bottom:10px">A company has recorded its total cost for different levels of activity over the last five months as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Month</th>
    <th>Activity level (units)</th>
    <th>Total cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">7</td>
    <td>300</td>
    <td>17,500</td>
  </tr>
  <tr>
    <td style="text-align:left">8</td>
    <td>360</td>
    <td>19,500</td>
  </tr>
  <tr>
    <td style="text-align:left">9</td>
    <td>400</td>
    <td>20,500</td>
  </tr>
  <tr>
    <td style="text-align:left">10</td>
    <td>320</td>
    <td>18,500</td>
  </tr>
  <tr>
    <td style="text-align:left">11</td>
    <td>280</td>
    <td>17,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The equation for total cost is being calculated using regression analysis on the above data. The equation for total cost is of the general form "y = a + bx" and the value of "b" has been calculated correctly as 29.53.</p>
<p style="margin-bottom:10px">2. What is the value of "a" (to the nearest $) in the total cost equation?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">7,338</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">8,796</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">10,430</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">10,995</span></div>
''',
    # Chapter 3 (index 2) question 10 — EBQ model effect on order quantity and average stock; ans C (both decrease)
    (2, 10): '''
<p style="margin-bottom:10px">Alpha Co buys material X from a supplier that is located next to its factory. When Alpha places an order for material X, the supplier sets up a special production run, and it can take several days for the order to be fulfilled. The supplier delivers material X to Alpha Co in small batches from the time the order is placed until the order is complete.</p>
<p style="margin-bottom:10px">Alpha currently uses the economic order quantity model to determine the order quantity of material X, but a new management accountant has suggested that the economic batch quantity model (EBQ) would be more appropriate. This would have no effect on the total quantity of material X used during the year.</p>
<p style="margin-bottom:10px">10. What would be the effect of adopting the EBQ model?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Order quantity</th>
    <th>Average stock level</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>Decrease</td>
    <td>Increase</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Increase</td>
    <td>Decrease</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">Decrease</td>
    <td class="green-cell">Decrease</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>Increase</td>
    <td>Increase</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Order quantity Decrease, Average stock Increase</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Order quantity Increase, Average stock Decrease</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Order quantity Decrease, Average stock Decrease</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Order quantity Increase, Average stock Increase</span></div>
''',
    # Chapter 17 (index 16) question 9 — effective interest rates for Exe (semi-annual) and Wye (4-year lump); ans C (4.04%, 4.66%)
    (16, 9): '''
<p style="margin-bottom:10px">An investor has the choice between two investments. Investment Exe offers interest of 4% per year compounded semi-annually for a period of three years. Investment Wye offers one interest payment of 20% at the end of its four-year life.</p>
<p style="margin-bottom:10px">9. What is the annual effective interest rate offered by the two investments?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Investment Exe</th>
    <th>Investment Wye</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>4.00%</td>
    <td>4.66%</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>4.00%</td>
    <td>5.00%</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">4.04%</td>
    <td class="green-cell">4.66%</td>
  </tr>
     <tr>
     <td style="text-align:left">D</td>
     <td>4.04%</td>
     <td>5.00%</td>
   </tr>
 </table>
 <div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">A: 4.00% / 4.66%</span></div>
 <div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">B: 4.00% / 5.00%</span></div>
 <div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">C: 4.04% / 4.66%</span></div>
 <div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">D: 4.04% / 5.00%</span></div>
 ''',
     # Chapter 6 (index 5) question 7 — reduction in profit if marginal instead of absorption costing; ans 10000
    (5, 7): '''
<p style="margin-bottom:10px">A company has budgeted the following unit costs and revenue of a product:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Cost element</th>
    <th>$ per unit</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales price</td>
    <td>50</td>
  </tr>
  <tr>
    <td style="text-align:left">Variable production cost</td>
    <td>18</td>
  </tr>
  <tr>
    <td style="text-align:left">Fixed production cost</td>
    <td>10</td>
  </tr>
</table>
<p style="margin-bottom:10px">In the most recent period, 2,000 units were produced and 1,000 units were sold. Actual sales price, variable production cost per unit and total fixed production costs were all as budgeted. Fixed production costs were over absorbed by $4,000. There was no opening inventory for the period.</p>
<p style="margin-bottom:10px">7. What would be the reduction in profit for the period if the company had used marginal costing rather than absorption costing? (Answer in $)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$4,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$6,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$10,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$14,000</span></div>
''',
    # Chapter 21 (index 20) question 5 — pie chart angle for Rugby; ans C (90 degrees)
    (20, 5): '''
<p style="margin-bottom:10px">A group of 60 trainee accountants were asked about their favourite sport. They chose as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Sport</th>
    <th>Number</th>
  </tr>
  <tr>
    <td style="text-align:left">Rugby</td>
    <td>15</td>
  </tr>
  <tr>
    <td style="text-align:left">Cricket</td>
    <td>12</td>
  </tr>
  <tr>
    <td style="text-align:left">Swimming</td>
    <td>12</td>
  </tr>
  <tr>
    <td style="text-align:left">Basketball</td>
    <td>11</td>
  </tr>
  <tr>
    <td style="text-align:left">Athletics</td>
    <td>10</td>
  </tr>
</table>
<p style="margin-bottom:10px">The data is to be presented in a pie chart.</p>
<p style="margin-bottom:10px">5. What will be the angle of the segment which represents rugby?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">15°</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">60°</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">90°</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">120°</span></div>
''',
    # Chapter 8 (index 7) question 4 — variable production cost per unit (high-low); ans B (1.25)
    (7, 4): '''
<p style="margin-bottom:10px">The total cost of production for two levels of activity is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Level</th>
    <th>Production (units)</th>
    <th>Total cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">Level 1</td>
    <td>3,000</td>
    <td>6,750</td>
  </tr>
  <tr>
    <td style="text-align:left">Level 2</td>
    <td>5,000</td>
    <td>9,250</td>
  </tr>
</table>
<p style="margin-bottom:10px">The variable production cost per unit and the total fixed production cost both remain constant in the range of activity shown.</p>
<p style="margin-bottom:10px">4. What is the variable production cost per unit?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$0.80</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$1.25</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$1.85</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$2.25</span></div>
''',
    # Chapter 17 (index 16) question 12 — discounted payback period (12% cost of capital); ans C (between Y3 and Y4)
    (16, 12): '''
<p style="margin-bottom:10px">An organisation is considering investing in a new machine which costs $150,000. The following cash inflows are expected to arise in the next five years:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Cash inflow ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">1</td>
    <td>43,000</td>
  </tr>
  <tr>
    <td style="text-align:left">2</td>
    <td>51,000</td>
  </tr>
  <tr>
    <td style="text-align:left">3</td>
    <td>56,000</td>
  </tr>
  <tr>
    <td style="text-align:left">4</td>
    <td>70,000</td>
  </tr>
  <tr>
    <td style="text-align:left">5</td>
    <td>58,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The organisation's cost of capital is 12%.</p>
<p style="margin-bottom:10px">12. What is the discounted payback period of the new machine?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Between Years 1 and 2</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Between Years 2 and 3</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Between Years 3 and 4</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Between Years 4 and 5</span></div>
''',
    # Chapter 8 (index 7) question 9 — total cost for 1,000 units with step-up in fixed cost; ans C (59000)
    (7, 9): '''
<p style="margin-bottom:10px">The following production and total cost information relates to a single product organisation for the last three months:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Month</th>
    <th>Production (units)</th>
    <th>Total cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">1</td>
    <td>1,200</td>
    <td>66,600</td>
  </tr>
  <tr>
    <td style="text-align:left">2</td>
    <td>900</td>
    <td>58,200</td>
  </tr>
  <tr>
    <td style="text-align:left">3</td>
    <td>1,400</td>
    <td>68,200</td>
  </tr>
</table>
<p style="margin-bottom:10px">The variable cost per unit is constant up to production of 2,000 units per month but the monthly total fixed cost increases by $6,000 when production reaches 1,100 units per month.</p>
<p style="margin-bottom:10px">What is the total cost for a month when 1,000 units are produced?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$54,200</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$55,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$59,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$60,200</span></div>
''',
    # Chapter 3 (index 2) question 7 — EOQ and holding cost effects of increase in ordering cost; ans A (both higher)
    (2, 7): '''
<p style="margin-bottom:10px">A company always determines its order quantity for a key component using the Economic Order Quantity (EOQ) model.</p>
<p style="margin-bottom:10px">7. What would be the effects on the EOQ and the total annual holding cost of an increase in the cost of ordering a batch of raw material?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>EOQ</th>
    <th>Total annual holding cost</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td class="green-cell">Higher</td>
    <td class="green-cell">Higher</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>Higher</td>
    <td>Lower</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td>Lower</td>
    <td>Higher</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>Lower</td>
    <td>Lower</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">EOQ Higher, Holding cost Higher</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">EOQ Higher, Holding cost Lower</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">EOQ Lower, Holding cost Higher</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">EOQ Lower, Holding cost Lower</span></div>
''',
    # Chapter 7 (index 6) question 5 — gross profit for product A in joint costing; ans 3840
    (6, 5): '''<p style="margin-bottom:10px">Two joint products A and B are produced in a process. Data for the process for the last period is as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Product</th>
    <th>Sales (tonnes)</th>
    <th>Production (tonnes)</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>480</td>
    <td>600</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>320</td>
    <td>400</td>
  </tr>
</table>
<p style="margin-bottom:10px">Common production costs in the period were $12,000. There was no opening inventory. Both products had a gross profit margin of 40%. Common production costs were apportioned on a physical basis.</p>
<p style="margin-bottom:10px">5. What was the gross profit for product A in the period? (Answer in $)</p>''',
    # Chapter 7 (index 6) question 7 — NOT acceptable method of accounting for inventories; ans B (LIFO)
    (6, 7): '''<p style="margin-bottom:10px">7. Which of the following is NOT an acceptable method of accounting for by-products?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Net realisable value of the by-product is deducted from the cost of the main product</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Pre-separation costs are apportioned to the by-product to calculate its profit</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Sales value of the by-product is deducted from the cost of the main product</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">By-product income less post-separation costs is added to the sales of the main product</span></div>''',
    # Chapter 8 (index 7) question 7 — total cost at 20,000 units (step-up fixed cost); ans C (160000)
    (7, 7): '''
<p style="margin-bottom:10px">An organisation has the following total costs at two activity levels:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Activity level (units)</th>
    <th>Total cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">17,000</td>
    <td>140,000</td>
  </tr>
  <tr>
    <td style="text-align:left">22,000</td>
    <td>170,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">Variable cost per unit is constant in this range of activity and there is a step up of $5,000 in the total fixed costs when activity exceeds 18,000 units.</p>
<p style="margin-bottom:10px">7. What is the total cost at an activity level of 20,000 units?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$155,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$158,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$160,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$163,000</span></div>
''',
    # Chapter 8 (index 7) question 12 — variable element at 5,000 units (increases by $1 above 7,000); ans A (2.00)
    (7, 12): '''
<p style="margin-bottom:10px">The following observations have been made of total overhead cost:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Output level (units)</th>
    <th>Total overhead cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">5,000</td>
    <td>14,000</td>
  </tr>
  <tr>
    <td style="text-align:left">10,000</td>
    <td>27,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The variable element of total overhead cost is known to increase by $1 per unit at output levels above 7,000 units.</p>
<p style="margin-bottom:10px">12. What is the variable element of total overhead cost at an output level of 5,000 units?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$2.00 per unit</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$2.60 per unit</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$3.20 per unit</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$3.60 per unit</span></div>
''',
    # Chapter 8 (index 7) question 13 — variable cost per unit (semi-variable, step at 30,000); ans A (4.00)
    (7, 13): '''
<p style="margin-bottom:10px">A company has the following data for a semi-variable cost:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Activity level (units)</th>
    <th>Total cost ($)</th>
  </tr>
  <tr>
    <td style="text-align:left">17,000</td>
    <td>140,000</td>
  </tr>
  <tr>
    <td style="text-align:left">22,000</td>
    <td>170,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The fixed element of total cost increases by $8,000 at output levels in excess of 30,000 units.</p>
<p style="margin-bottom:10px">13. What is the variable cost per unit?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$4.00</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$4.20</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$4.22</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$4.25</span></div>
''',
    # Chapter 8 (index 7) question 16 — variable overhead cost per unit (high-low); ans A (6.00)
    (7, 16): '''<p style="margin-bottom:10px">A company's total overhead varies with output level. It has recorded the following observations of output and total overhead cost:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Output level</th>
    <th>Total overhead cost</th>
  </tr>
  <tr>
    <td style="text-align:left">100,000 units</td>
    <td>$800,000</td>
  </tr>
  <tr>
    <td style="text-align:left">400,000 units</td>
    <td>$2,500,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">There is an increase in fixed costs of $200,000 when output exceeds 300,000 units.</p>
<p style="margin-bottom:10px">16. Using the high low method, what is the variable overhead cost per unit?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$5.00 per unit</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$5.67 per unit</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$6.25 per unit</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$6.60 per unit</span></div>''',
    # Chapter 8 (index 7) question 20 — variable overhead cost per unit (to nearest cent); ans 1.65
    (7, 20): '''<p style="margin-bottom:10px">The following shows the total overhead costs for given levels of a company's total output:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Output units</th>
    <th>Cost $</th>
  </tr>
  <tr>
    <td style="text-align:left">1,000</td>
    <td>4,000</td>
  </tr>
  <tr>
    <td style="text-align:left">3,000</td>
    <td>7,300</td>
  </tr>
  <tr>
    <td style="text-align:left">4,000</td>
    <td>9,450</td>
  </tr>
</table>
<p style="margin-bottom:10px">A step up in fixed costs of $500 occurs at an output level of 3,500 units. Variable cost per unit is constant.</p>
<p style="margin-bottom:10px">20. What would be the variable overhead cost per unit (to the nearest $0.01) using the high low method? (Answer in $)</p>''',
    # Chapter 8 (index 7) question 23 — variable cost for each unit of output above 15,000 units; ans A
    (7, 23): '''<p style="margin-bottom:10px">The following observations of output and cost have been made:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Output (units)</th>
    <th>Cost</th>
  </tr>
  <tr>
    <td style="text-align:left">8,000</td>
    <td>$39,400</td>
  </tr>
  <tr>
    <td style="text-align:left">20,000</td>
    <td>$68,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">It is known that at output levels above 15,000 units, variable cost per unit drops by $1 per unit for all subsequent units produced.</p>
<p style="margin-bottom:10px">23. What is the variable cost for each unit of output above 15,000 units?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$1.80</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$0.97</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$2.80</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$3.40</span></div>''',
    # Chapter 11 (index 10) question 8 — Blue Co probability distribution; ans C
    (10, 8): '''
<p style="margin-bottom:10px">Based on past experience, Blue Co estimates the following sales volume in the first week of July 20X4:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Sales volume (units)</th>
    <th>Probability</th>
  </tr>
  <tr>
    <td style="text-align:left">2,000</td>
    <td>0.3</td>
  </tr>
  <tr>
    <td style="text-align:left">8,000</td>
    <td>0.2</td>
  </tr>
  <tr>
    <td style="text-align:left">5,000</td>
    <td>0.5</td>
  </tr>
</table>
<p style="margin-bottom:10px">What is the expected sales volume for the week?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">11,000 units</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">2,500 units</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">4,700 units</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">5,500 units</span></div>
''',
    # Chapter 22 (index 21) question 6 — normal distribution, late deliveries; ans B
    (21, 6): '''
<p style="margin-bottom:10px">A mail order firm promises delivery within 7 days of receipt of an order. In fact, the delivery time is normally distributed with a mean of 6 days and a standard deviation of 2 days.</p>
<p style="margin-bottom:10px">6. What proportion of customers receive their orders late?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">0.1915</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">0.3085</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">0.5000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">0.6915</span></div>
''',
    # Chapter 12 (index 11) question 3 — linear regression analysis; ans B
    (11, 3): '''<p style="margin-bottom:10px">An organisation is using linear regression analysis to establish an equation that shows a relationship between advertising expenditure and sales. It will then use the equation to predict sales for given levels of advertising expenditure. Data for the last five periods are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Period</th>
    <th>Advertising expenditure $000</th>
    <th>Sales $000</th>
  </tr>
  <tr><td style="text-align:left">1</td><td>17</td><td>108</td></tr>
  <tr><td style="text-align:left">2</td><td>19</td><td>116</td></tr>
  <tr><td style="text-align:left">3</td><td>24</td><td>141</td></tr>
  <tr><td style="text-align:left">4</td><td>22</td><td>123</td></tr>
  <tr><td style="text-align:left">5</td><td>18</td><td>112</td></tr>
</table>
<p style="margin-bottom:10px">3. What are the values of &Sigma;x, &Sigma;y and n that need to be inserted into the appropriate formula?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">&Sigma;x $600,000, &Sigma;y $100,000, n = 5</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">&Sigma;x $100,000, &Sigma;y $600,000, n = 5</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">&Sigma;x $600,000, &Sigma;y $100,000, n = 10</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">&Sigma;x $100,000, &Sigma;y $600,000, n = 10</span></div>''',
    # Chapter 13 (index 12) question 2 — time series forecast; ans B
    (12, 2): '''<p style="margin-bottom:10px">A time series model of sales volume has the following trend and additive seasonal variation:</p>
<p style="margin-bottom:10px"><b>Trend</b><br>Y = 5,000 + 4,000 X</p>
<p style="margin-bottom:10px">Where Y = quarterly sales volume in units.<br>X = the quarter number (where the first quarter of 20X6 = quarter 17, the second quarter of 20X6 = quarter 18, etc).</p>
<p style="margin-bottom:10px"><b>Seasonal variation</b></p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Quarter</th>
    <th>Variation (units)</th>
  </tr>
  <tr><td style="text-align:left">First</td><td>+3,000</td></tr>
  <tr><td style="text-align:left">Second</td><td>+1,000</td></tr>
  <tr><td style="text-align:left">Third</td><td>&ndash;1,500</td></tr>
  <tr><td style="text-align:left">Fourth</td><td>&ndash;2,500</td></tr>
</table>
<p style="margin-bottom:10px">2. What would be the time series forecast of sales units for the third quarter of 20X7?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">79,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">95,500</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">97,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">98,500</span></div>''',
    # Chapter 13 (index 12) question 5 — forecast sales volume for Q4; ans 4053 units
    (12, 5): '''<p style="margin-bottom:10px">An additive time series has the following trend and seasonal variations:</p>
<p style="margin-bottom:10px"><b>Trend:</b><br>Y = 4,000 + 6X</p>
<p style="margin-bottom:10px">Where Y = sales in units and X = the number of quarters, with the first quarter of 20X6 being 1, the second quarter of 20X6 being 2 etc.</p>
<p style="margin-bottom:10px"><b>Seasonal variation:</b></p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Quarter</th>
    <th>1</th>
    <th>2</th>
    <th>3</th>
    <th>4</th>
  </tr>
  <tr>
    <td style="text-align:left">Quarterly variation (units)</td>
    <td>&ndash;4</td>
    <td>&ndash;2</td>
    <td>+1</td>
    <td>+5</td>
  </tr>
</table>
<p style="margin-bottom:10px">5. What is the forecast sales volume for the fourth quarter of 20X7? (Answer in units)</p>''',
    # Chapter 16 (index 15) question 6 — present value at 4% interest; ans 31164
    (15, 6): '''<p style="margin-bottom:10px">J Co has decided to lease a machine. Five yearly payments of $7,000 will be required, with the first being required in one year.</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Annuity factor 4%</th>
  </tr>
  <tr><td style="text-align:left">1</td><td>0.962</td></tr>
  <tr><td style="text-align:left">2</td><td>1.886</td></tr>
  <tr><td style="text-align:left">3</td><td>2.775</td></tr>
  <tr><td style="text-align:left">4</td><td>3.630</td></tr>
  <tr><td style="text-align:left">5</td><td>4.452</td></tr>
</table>
<p style="margin-bottom:10px">6. Using an interest rate of 4%, what is the present value ($) of the lease payments? (Answer in $)</p>''',
    # Chapter 16 (index 15) question 7 — present value of lease payments; ans A
    (15, 7): '''
<p style="margin-bottom:10px">Tubal Co has leased a fleet of vehicles for five years, paying $3,000 at the beginning of each year. The following discount factors are provided:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Annuity factors @ 10%</th>
  </tr>
  <tr><td style="text-align:left">0</td><td>1</td></tr>
  <tr><td style="text-align:left">1</td><td>0.909</td></tr>
  <tr><td style="text-align:left">2</td><td>1.736</td></tr>
  <tr><td style="text-align:left">3</td><td>2.487</td></tr>
  <tr><td style="text-align:left">4</td><td>3.170</td></tr>
  <tr><td style="text-align:left">5</td><td>3.791</td></tr>
</table>
<p style="margin-bottom:10px">7. What is the present value of the lease payments?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$12,510</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$11,373</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$9,510</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$15,000</span></div>
''',
    # Chapter 18 (index 17) question 4 — budgeted cost of goods sold; ans C
    (17, 4): '''
<p style="margin-bottom:10px">Bling has estimated the following for the next budget period:</p>
<table class="fixed-table">
  <tr><th>$000</th><th></th></tr>
  <tr><td>Sales</td><td>5,000</td></tr>
  <tr><td>Fixed manufacturing costs</td><td>2,000</td></tr>
</table>
<p style="margin-bottom:10px">Bling's variable manufacturing costs are budgeted to be 40% of sales revenue.</p>
<p style="margin-bottom:10px">Inventory levels are expected to remain constant.</p>
<p style="margin-bottom:10px">4. What is the budgeted cost of goods sold?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$2,000,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$3,000,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$4,000,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$5,000,000</span></div>
''',
    # Chapter 18 (index 17) question 13 — receipts from credit sales in cash budget; ans B
    (17, 13): '''
<p style="margin-bottom:10px">BD is preparing a cash budget. An extract from its sales budget shows the following sales:</p>
<table class="fixed-table">
  <tr><th>$</th><th></th></tr>
  <tr><td>March</td><td>60,000</td></tr>
  <tr><td>April</td><td>70,000</td></tr>
  <tr><td>May</td><td>55,000</td></tr>
  <tr><td>June</td><td>65,000</td></tr>
</table>
<p style="margin-bottom:10px">40% of its sales are expected to be for cash. Of its credit sales, 70% are expected to pay in the month after sale and take a 2% discount; 27% are expected to pay in the following month (the second month after sale), and the remainder are presumed to be irrecoverable.</p>
<p style="margin-bottom:10px">13. What amount should be included for receipts from sales in the cash budget for May?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$38,532</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$60,532</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$64,220</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$65,200</span></div>
''',
    # Chapter 18 (index 17) question 19 — cash receipts from customers; ans 74896
    (17, 19): '''<p style="margin-bottom:10px">Cash sales of a company are 10% of total sales revenue with the remainder on credit. Credit sales are settled as follows:</p>
<div class="numitem"><span class="numitem-k">&bull;</span><span>40% in the month of sales net of a 2% settlement discount</span></div>
<div class="numitem"><span class="numitem-k">&bull;</span><span>60% in the month after sale</span></div>
<p style="margin-bottom:10px">The following sales revenues are budgeted for the next two months:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Month</th>
    <th>$</th>
  </tr>
  <tr><td style="text-align:left">1</td><td>80,000</td></tr>
  <tr><td style="text-align:left">2</td><td>70,000</td></tr>
</table>
<p style="margin-bottom:10px">Cash customers do not receive a discount.</p>
<p style="margin-bottom:10px">19. What amount will be budgeted to be received from customers in month 2? (Answer in $)</p>''',
    # Chapter 6 (index 5) question 4 — absorption vs marginal costing profit combinations; ans C
    (5, 4): '''
<p style="margin-bottom:10px">A company manufactures and sells a single product. In two consecutive months the following levels of production and sales (in units) occurred:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Month 1</th>
    <th>Month 2</th>
  </tr>
  <tr>
    <td style="text-align:left">Sales (units)</td>
    <td>2,600</td>
    <td>3,400</td>
  </tr>
  <tr>
    <td style="text-align:left">Production (units)</td>
    <td>2,700</td>
    <td>3,200</td>
  </tr>
</table>
<p style="margin-bottom:10px">Profits or losses have been calculated for each month using both absorption and marginal costing principles.</p>
<p style="margin-bottom:10px">4. Which of the following combinations of profit/(loss) for the two months is consistent with the above data?</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Absorption M1</th>
    <th>Absorption M2</th>
    <th>Marginal M1</th>
    <th>Marginal M2</th>
  </tr>
  <tr>
    <td style="text-align:left">A</td>
    <td>$200</td>
    <td>$3,400</td>
    <td>($400)</td>
    <td>$2,200</td>
  </tr>
  <tr>
    <td style="text-align:left">B</td>
    <td>($400)</td>
    <td>$3,400</td>
    <td>$200</td>
    <td>$2,200</td>
  </tr>
  <tr>
    <td style="text-align:left">C</td>
    <td class="green-cell">$200</td>
    <td class="green-cell">$2,200</td>
    <td class="green-cell">($400)</td>
    <td class="green-cell">$3,400</td>
  </tr>
  <tr>
    <td style="text-align:left">D</td>
    <td>($400)</td>
    <td>$2,200</td>
    <td>$200</td>
    <td>$3,400</td>
  </tr>
</table>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Abs M1 $200, Abs M2 $3,400, Marg M1 ($400), Marg M2 $2,200</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Abs M1 ($400), Abs M2 $3,400, Marg M1 $200, Marg M2 $2,200</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Abs M1 $200, Abs M2 $2,200, Marg M1 ($400), Marg M2 $3,400</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Abs M1 ($400), Abs M2 $2,200, Marg M1 $200, Marg M2 $3,400</span></div>
''',
    # Chapter 18 (index 17) question 14 — cash budget receipts; ans C
    # Chapter 5 (index 4) question 6 — total overheads for production cost centre G; ans B
    (4, 6): '''
<p style="margin-bottom:10px">A factory consists of two production cost centres (G and H) and two service cost centres (J and K). The total overheads allocated and apportioned to each centre are as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>G</th>
    <th>H</th>
    <th>J</th>
    <th>K</th>
  </tr>
  <tr>
    <td style="text-align:left">Overheads</td>
    <td>$40,000</td>
    <td>$50,000</td>
    <td>$30,000</td>
    <td>$18,000</td>
  </tr>
</table>
<p style="margin-bottom:10px">The work done by the service cost centres can be represented as follows:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>G</th>
    <th>H</th>
    <th>J</th>
    <th>K</th>
  </tr>
  <tr>
    <td style="text-align:left">Percentage of service cost centre J to</td>
    <td>30%</td>
    <td>70%</td>
    <td>&ndash;</td>
    <td>&ndash;</td>
  </tr>
  <tr>
    <td style="text-align:left">Percentage of service cost centre K to</td>
    <td>50%</td>
    <td>40%</td>
    <td>10%</td>
    <td>&ndash;</td>
  </tr>
</table>
<p style="margin-bottom:10px">The company apportions service cost centre costs to production cost centres using a method that fully recognises any work done by one service cost centre for another.</p>
<p style="margin-bottom:10px">What are the total overheads for production cost centre G after the reapportionment of all service cost centre costs?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$58,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$58,540</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$59,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$59,540</span></div>
''',
    # Chapter 9 (index 8) question 9 — wage journal entry; ans C
    (8, 9): '''
<p style="margin-bottom:10px">9. Which journal entry correctly records the wage-related cost?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Dr Work in progress $3,500<br>Cr Wages payable $3,500</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Dr Wage expense $3,500<br>Cr Wages payable $3,500</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Dr Work in progress $2,000<br>Dr Factory overhead $1,500<br>Cr Wages payable $3,500</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Dr Work in progress $3,500<br>Cr Factory overhead $1,500<br>Cr Wage expense $2,000</span></div>
''',
    # Chapter 14 (index 13) question 2 — fuel index numbers; which statements are true; ans B
    (13, 2): '''
<p style="margin-bottom:10px">The table below contains details of an airline's expenditure on aviation fuel:</p>
<table class="fixed-table">
  <tr>
    <th style="text-align:left">Year</th>
    <th>Total expenditure on aviation fuel ($m)</th>
    <th>Total distance flown (km)</th>
    <th>Fuel price index</th>
  </tr>
  <tr>
    <td style="text-align:left">1</td>
    <td>600</td>
    <td>4,200</td>
    <td>120</td>
  </tr>
  <tr>
    <td style="text-align:left">2</td>
    <td>1,440</td>
    <td>4,620</td>
    <td>240</td>
  </tr>
</table>
<p style="margin-bottom:10px">The following statements relate to the changes between Year 1 and Year 2.</p>
<div class="numitem"><span class="numitem-k">1</span><span>The quantity of fuel consumed increased by 140%</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>The quantity of fuel consumed increased by 20%</span></div>
<div class="numitem"><span class="numitem-k">3</span><span>The quantity of fuel consumed per km flown increased by 20%</span></div>
<div class="numitem"><span class="numitem-k">4</span><span>The quantity of fuel consumed per km flown increased by 109%</span></div>
<p style="margin-bottom:10px">Which statements are true?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1 only</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">2 only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">2 and 3 only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">2 and 4 only</span></div>
''',
    # Chapter 25 (index 24) question 7 — effect on current & acid test ratio of buying inventory on credit; both decrease
    (24, 7): '''
<p style="margin-bottom:10px">A company has current assets of $1.8 million, including inventory of $0.5 million, and current liabilities of $1 million.</p>
<p style="margin-bottom:10px">7. What would be the effects on the current ratio and acid test ratio if the company purchased additional raw material inventory on three months' credit?</p>
<table class="fixed-table tf-table" data-key="DD">
  <tr>
    <th style="text-align:left">&nbsp;</th>
    <th>Increase</th>
    <th>Decrease</th>
  </tr>
  <tr>
    <td style="text-align:left">Current ratio</td>
    <td class="tf-cell" data-stmt="increase">&nbsp;</td>
    <td class="tf-cell" data-stmt="decrease">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Acid test ratio</td>
    <td class="tf-cell" data-stmt="increase">&nbsp;</td>
    <td class="tf-cell" data-stmt="decrease">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 25 (index 24) question 8 — ROCE; drop stray worked-answer text and Q7 data table
    (24, 8): '''<p style="margin-bottom:10px">A retailer has two divisions, North and South. Both sell similar products and all prices are set centrally. All shop premises are rented. Shop rental costs in the South division are lower than in the North division due to a government subsidy given to landlords.</p>
<p style="margin-bottom:10px">8. Which of the following measures would NOT provide a fair comparison of the performance of the management of the two divisions?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Gross profit</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Return on capital employed</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Turnover per square metre of shop floor space</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Asset turnover</span></div>''',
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
<table class="fixed-table abac-table tf-table" data-key="MMAA">
  <tr>
    <th>Statement</th>
    <th>Absorption Costing</th>
    <th>Marginal Costing</th>
  </tr>
  <tr>
    <td>It is easy to use</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="M">&nbsp;</td>
  </tr>
  <tr>
    <td>It is useful for decision making</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="M">&nbsp;</td>
  </tr>
  <tr>
    <td>It values inventory in line with International Accounting Standards</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="M">&nbsp;</td>
  </tr>
  <tr>
    <td>It assists in controlling overhead costs</td>
    <td class="tf-cell" data-stmt="A">&nbsp;</td>
    <td class="tf-cell" data-stmt="M">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 6 (index 5) question 12 — marginal costing profit working + retained statements; answer $27000
    (4, 3): '''
<p style="margin-bottom:10px">A cost centre has an overhead absorption rate of $4.25 per machine hour, based on a budgeted activity level of 12,400 machine hours.</p>
<p>In the period covered by the budget, actual machine hours worked were 2% more than the budgeted hours and the actual overhead expenditure incurred in the cost centre was $56,389.</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">$1,054 over absorbed</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">$2,635 under absorbed</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">$3,689 over absorbed</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">$3,689 under absorbed</span></div>
''',
    (4, 7): '''
<p style="margin-bottom:10px">A company uses an overhead absorption rate of $4.50 per machine hour, based on 22,000 budgeted machine hours for the period. During the last period the actual total overhead expenditure amounted to $95,000 and 20,000 machine hours were recorded.</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Under absorbed by $5,000</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Under absorbed by $4,000</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Over absorbed by $5,000</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Over absorbed by $4,000</span></div>
''',
    (5, 12): '''
<p style="margin-bottom:10px">Using the data in the previous question, what is the profit under marginal costing?</p>
<table class="fixed-table">
  <tr><th style="text-align:left">&nbsp;</th><th>$</th></tr>
  <tr><td>Absorption costing profit</td><td>36,000</td></tr>
  <tr><td>Less: rise in inventory &times; fixed production overhead per unit (2,000 &times; $4.50)</td><td>(9,000)</td></tr>
  <tr><td><b>Marginal costing profit</b></td><td><b>?</b></td></tr>
</table>
<p style="margin-bottom:10px">What is the marginal costing profit? (Answer in $)</p>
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
    # True/False questions - clickable tables (statements extracted from PDF)
    # Chapter 1 (index 0) question 11 - management information T/F
    (0, 11): '''
<p style="margin-bottom:10px">11. Indicate whether each of the following statements about management information is true or false.</p>
<table class="fixed-table tf-table" data-key="TT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Management information should have some value otherwise it would not be worth the cost of collecting and communicating it</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Management information only needs to be accurate enough for its purpose</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 1 (index 0) question 13 - data T/F
    (0, 13): '''
<p style="margin-bottom:10px">13. Indicate whether each of the following statements about data is true or false.</p>
<table class="fixed-table tf-table" data-key="FT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Primary data is usually less expensive to produce than secondary data because it is available from within the organisation</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Information is data that has been organised so that it can be used for a purpose</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 1 (index 0) question 14 - big data T/F
    (0, 14): '''
<p style="margin-bottom:10px">14. Indicate whether each of the following statements about big data is true or false.</p>
<table class="fixed-table tf-table" data-key="TT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Big data allows organisations to understand their stakeholders</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Big data can be used to forecast demand</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 1 (index 0) question 22 - internal/external sources of information (ans AC)
    (0, 22): '''
<p style="margin-bottom:10px">22. Businesses have access to both internal and external sources of information.</p>
<p style="margin-bottom:10px">Which TWO of the following are examples of external sources of information?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Customer feedback</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">An aged receivables report</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Statistics provided in the Financial Times</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">An aged payables report</span></div>
''',
    # Chapter 2 (index 1) question 2 - materials procurement T/F
    (1, 2): '''
<p style="margin-bottom:10px">The following statements relate to controls in the material procurement procedures of a company:</p>
<div class="numitem"><span class="numitem-k">1</span><span>All purchase requisitions are prepared in the purchasing department from where they are then sent out to suppliers</span></div>
<div class="numitem"><span class="numitem-k">2</span><span>All goods received are recorded in the goods inwards department</span></div>
<p style="margin-bottom:10px">2. Are these statements TRUE or FALSE?</p>
<table class="fixed-table tf-table" data-key="FT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. All purchase requisitions are prepared in the purchasing department from where they are then sent out to suppliers</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. All goods received are recorded in the goods inwards department</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 9 (index 8) question 3 - costing methods T/F
    (8, 3): '''
<p style="margin-bottom:10px">3. Is each of the following statements about costing methods true or false?</p>
<table class="fixed-table tf-table" data-key="FT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Job costing is only applicable to service organizations</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Batch costing can be used when a number of identical products are manufactured together</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 11 (index 10) question 5 - stratified random sampling T/F
    (10, 5): '''
<p style="margin-bottom:10px">5. Is each of the following statements about stratified random sampling true or false?</p>
<table class="fixed-table tf-table" data-key="FTF">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Every item in the population has an equal chance of being selected</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. The sample proportionately represents items in different sub-populations</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">3. The sample is more representative of the target populations than the accessible population</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 17 (index 16) question 14 - investment chart T/F
    (16, 14): '''
<figure class="fig fig-image" style="max-width:640px"><img data-src="ef547be75646411b.png" alt="NPV chart showing discounted values of a capital investment project"></figure>
<p style="margin-bottom:10px">14. Are the following statements, relating to the above chart, true or false?</p>
<table class="fixed-table tf-table" data-key="FF">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. The capital investment amount is $120,000</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. The IRR is more than 15%</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 19 (index 18) question 15 - annual budgets T/F
    (18, 15): '''
<p style="margin-bottom:10px">15. Is each of the following statements about annual budgets true or false?</p>
<table class="fixed-table tf-table" data-key="FT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. An annual budget that can be broken down into monthly budgets, which differ depending on the number of working days in each month, is called a flexible budget</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. An annual budget set before the start of a year based on a single level of estimated sales and production volumes is called a fixed budget</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 22 (index 21) question 11 - normal distribution T/F
    (21, 11): '''
<p style="margin-bottom:10px">11. Are each of the following statements true or false?</p>
<table class="fixed-table tf-table" data-key="TT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. The total area under the standard normal distribution curve is 1</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. In any normal distribution, the mean and the median are the same</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 22 (index 21) question 12 - big data T/F
    (21, 12): '''
<p style="margin-bottom:10px">12. Are the following statements about big data true or false?</p>
<table class="fixed-table tf-table" data-key="TT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. Unstructured data could include images</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Structured data makes data processing easier</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 23 (index 22) question 1 - standard marginal costing T/F
    (22, 1): '''
<p style="margin-bottom:10px">1. Is each of the following statements about a standard marginal costing system true or false?</p>
<table class="fixed-table tf-table" data-key="FT">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. It calculates fixed overhead per unit using a budgeted overhead absorption rate</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. It values finished goods inventory at the standard variable cost of production</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 24 (index 23) question 5 — Big Mart supermarket expansion; ans B
    (23, 5): '''
<p style="margin-bottom:10px">Big Mart is an international supermarket group that is well established in Homeland.</p>
<p style="margin-bottom:10px">The company has proposed opening up a chain of supermarkets in Awayland.</p>
<p style="margin-bottom:10px">5. Which of the following circumstances in Awayland is most likely to have a favourable effect on the performance of the proposed chain?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">There is a minimum wage.</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Real incomes have increased considerably over the last five years.</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Inflation has risen considerably in the last two years.</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">The rate of unemployment is very low.</span></div>
''',
    # Chapter 24 (index 23) question 5 — Big Mart supermarket expansion; ans B
    (23, 5): '''
<p style="margin-bottom:10px">Big Mart is an international supermarket group that is well established in Homeland.</p>
<p style="margin-bottom:10px">The company has proposed opening up a chain of supermarkets in Awayland.</p>
<p style="margin-bottom:10px">5. Which of the following circumstances in Awayland is most likely to have a favourable effect on the performance of the proposed chain?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">There is a minimum wage.</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Real incomes have increased considerably over the last five years.</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Inflation has risen considerably in the last two years.</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">The rate of unemployment is very low.</span></div>
''',
    # Chapter 24 (index 23) question 10 - balanced scorecard T/F
    (23, 10): '''
<p style="margin-bottom:10px">10. Are each of the following statements about the balanced scorecard true or false?</p>
<table class="fixed-table tf-table" data-key="FF">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>True</th>
    <th>False</th>
  </tr>
  <tr>
    <td style="text-align:left">1. The use of the balanced scorecard rather than a financial performance measure means that only short-term objectives are taken into account when measuring the performance of the organisation</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. Once key performance indicators have been set and used in the balance scorecard model, they cannot be changed as an organisation changes</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 24 (index 23) question 11 - balanced scorecard advantages/disadvantages T/F
    (23, 11): '''
<p style="margin-bottom:10px">11. Are each of the following statements about the balanced scorecard advantages or disadvantages of the method?</p>
<table class="fixed-table tf-table" data-key="TTFF">
  <tr>
    <th style="text-align:left">Statement</th>
    <th>Advantage</th>
    <th>Disadvantage</th>
  </tr>
  <tr>
    <td style="text-align:left">1. It discourages short-termism</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">2. It shows the importance of both financial and non-financial performance</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">3. The selection of performance indicators is subjective</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">4. It makes comparison with competitors difficult to achieve due to a lack of standardised performance indicators</td>
    <td class="tf-cell" data-stmt="true">&nbsp;</td>
    <td class="tf-cell" data-stmt="false">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 24 (index 23) question 12 - KPI classification table
    (23, 12): '''
<p style="margin-bottom:10px">12. Which balanced scorecard perspectives do the following key performance indicators belong to?</p>
<table class="fixed-table tf-table" data-key="CICI">
  <tr>
    <th style="text-align:left">Key performance indicator</th>
    <th>Customer</th>
    <th>Internal business process</th>
  </tr>
  <tr>
    <td style="text-align:left">Number of complaints in a given period</td>
    <td class="tf-cell" data-stmt="C">&nbsp;</td>
    <td class="tf-cell" data-stmt="I">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Amount of waste produced</td>
    <td class="tf-cell" data-stmt="C">&nbsp;</td>
    <td class="tf-cell" data-stmt="I">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Percentage of returning customers</td>
    <td class="tf-cell" data-stmt="C">&nbsp;</td>
    <td class="tf-cell" data-stmt="I">&nbsp;</td>
  </tr>
  <tr>
    <td style="text-align:left">Number of rejects in a given period</td>
    <td class="tf-cell" data-stmt="C">&nbsp;</td>
    <td class="tf-cell" data-stmt="I">&nbsp;</td>
  </tr>
</table>
''',
    # Chapter 10 (index 9) question 11 — product life cycle statement T/F; ans A
    (9, 11): '''<p style="margin-bottom:10px">The market growth stage of the product life cycle is characterised by increased demand, a decline in unit production costs, and increased earnings and cash flow generation.</p>
<p style="margin-bottom:10px">11. Is this statement true or false?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">True</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">False</span></div>''',
    # Chapter 19 (index 18) question 4 — fixed vs flexible budget; ans C
    (18, 4): '''
<p style="margin-bottom:10px">4. What is the primary difference between a fixed budget and a flexible budget?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">A fixed budget contains only fixed costs, while a flexible budget also contains variable costs</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">A fixed budget reflects different activity levels, while a flexible budget is prepared for a single level of activity</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">A fixed budget is prepared for a single level of activity, while a flexible budget is prepared for different activity levels</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">A fixed budget cannot be flexed to an actual level of activity, while a flexible budget can</span></div>
''',
    # Chapter 24 (index 23) question 13 — short-termism and KPIs, TWO correct; ans BD
    (23, 13): '''
<p style="margin-bottom:10px">13. Which TWO of the following statements relating to short-termism and key performance indicators (KPIs) are true?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Short-termism is likely to be promoted by adopting the balanced scorecard</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Short-termism is when the performance of an organisation in the short term is considered to be more important than it is in the long term</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Short-termism is when managers are more likely to be promoted in the short term rather than in the long term</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">If an organisation is following short-termism, financial KPIs are more likely to be manipulated by managers than non-financial KPIs</span></div>
''',
    # Chapter 23 (index 22) question 8 — actual production from the usage variance; ans C
    (22, 8): '''
<p style="margin-bottom:10px">The standard direct material cost per unit for a product has been calculated to be 10.5 litres at $2.50 per litre. Last month the actual price paid for 12,000 litres of material used was 4% above standard and the direct material usage variance was $1,815 favourable. No inventory of material is held.</p>
<p style="margin-bottom:10px">8. What was the actual production last month (in units)?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">1,074</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">1,119</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">1,212</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">1,258</span></div>
''',
    # Chapter 1 (index 0) question 17 — transactional data; ans B (PDF page 13)
    # Overrides truncated option D to add "changed"
    (0, 17): '''
<p style="margin-bottom:10px">Which of the following is an example of transactional data?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">A review by a customer on social media about the quality of material used in the product</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">The date the materials were last purchased from the supplier</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">The current location of the delivery van containing the new order of the materials</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">A customer telephone query about whether the materials in the product have changed</span></div>
''',

    # Chapter 4 (index 3) question 4 — overtime premium; ans B
    # raw_questions.json blocks are truncated (missing continuation words "hours" and "weekends"); PDF is source of truth
    (3, 4): '''
<p style="margin-bottom:10px">4. What is the &ldquo;overtime premium&rdquo;?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">The additional amount paid for hours worked in excess of the basic working hours</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">The additional payment over and above the normal hourly rate for hours worked in excess of the basic working hours</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">The benefit to the company of not having to pay salaried staff for working at weekends</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">The amount paid for working weekends and national holidays</span></div>
''',

    # Chapter 11 (index 10) question 3 — cluster sample; ans C
    # raw_questions.json option D is split across two blocks (truncated); PDF p89 is source of truth
    (10, 3): '''
<p style="margin-bottom:10px">3. Which of the following is an example of a cluster sample?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Selecting every 20th entry in a membership listing</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Taking the name of every company listed in a business telephone directory</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Selecting every entry in a telephone directory with the same postal or zip code</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Generating a list of numbers by random numbers and matching them to entries in a trade directory</span></div>
''',

    # Chapter 17 (index 16) question 1 — planning and control cycle; ans D
    (16, 1): '''
<p style="margin-bottom:10px">A company is planning a project to manufacture a new product for an existing customer.</p>
<p style="margin-bottom:10px">1. In a short-term decision-making context, which of the following would be a relevant cash flow?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Specific development costs already incurred</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">The cost of special material which will be purchased</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Depreciation on existing non-current assets</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">The original cost of raw materials currently in inventory which will be used on the project</span></div>
''',

    # Chapter 17 (index 16) question 7 — investment appraisal; project ranking; ans B
    (16, 7): '''
<p style="margin-bottom:10px">Projects X, Y and Z are independent projects. The following information is available:</p>
<table class="fixed-table">
  <tr>
    <th>Project</th>
    <th>Payback period</th>
    <th>NPV</th>
    <th>IRR</th>
  </tr>
  <tr>
    <td>X</td>
    <td>2.0 years</td>
    <td>$10,000</td>
    <td>15%</td>
  </tr>
  <tr>
    <td>Y</td>
    <td>3.0 years</td>
    <td>$15,000</td>
    <td>12%</td>
  </tr>
  <tr>
    <td>Z</td>
    <td>2.5 years</td>
    <td>$12,000</td>
    <td>18%</td>
  </tr>
</table>
<p style="margin-bottom:10px">7. Which project(s) should be selected if the company uses:</p>
<p style="margin-bottom:10px">(i) Payback period criterion (maximum 2.5 years)</p>
<p style="margin-bottom:10px">(ii) NPV criterion</p>
<p style="margin-bottom:10px">(iii) IRR criterion (minimum 15%)</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">X, Y and Z</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">X and Z only</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">X and Y only</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Y and Z only</span></div>
''',

    # Chapter 26 (index 25) question 17 — value analysis; ans B
    (25, 17): '''
<p style="margin-bottom:10px">Value analysis is a systematic method for the critical assessment of the functions of products and services, and the means by which the functions are fulfilled.</p>
<p style="margin-bottom:10px">Which of the following statements about value analysis is correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Value analysis aims to reduce the costs associated with producing Product XYZ as much as possible</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Value analysis considers the necessity of each of the individual features of Product XYZ</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Value analysis aims to produce Product XYZ at the required standard for the most economical cost</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Value analysis aims to redesign Product XYZ and thereby increase its value to the organisation</span></div>
''',    # Chapter 19 (index 18) question 3 — fixed budget statement; ans C
    (18, 3): '''
<p style="margin-bottom:10px">Which of the following statements relating to a fixed budget is correct?</p>
<div class="opt" data-k="A"><span class="opt-k">A</span><span class="opt-v">Should never be prepared as it has no purpose</span></div>
<div class="opt" data-k="B"><span class="opt-k">B</span><span class="opt-v">Is useful in evaluating a manager's performance by comparing actual costs against planned costs</span></div>
<div class="opt" data-k="C"><span class="opt-k">C</span><span class="opt-v">Shows planned results at the original budgeted activity level</span></div>
<div class="opt" data-k="D"><span class="opt-k">D</span><span class="opt-v">Is changed only if the actual level of activity is different than originally budgeted</span></div>
''',}

ANS_OVERRIDE = {
    (24, 1): 'A',
    (1, 7): 'B',
    (1, 8): 'D',
    (2, 2): 'D',
    (2, 7): 'A',
    (2, 10): 'C',
    (5, 4): 'C',  # PDF p50: 'The correct answer is C.' (was D — fixed)
    (6, 2): 'C',
    (6, 9): 'C',
    (17, 4): 'C',
    (17, 13): 'B',
    (20, 4): 'A',
    # numeric-answer questions whose option list contains the keyed value
    (4, 10): 'C',      # $75,467
    (4, 11): 'B',      # $124,000
    (5, 7): 'C',      # $10,000
    (7, 19): 'A',     # $13,680
    (17, 17): 'B',    # 108,500 kg
    (17, 18): 'C',    # $58,200
    (18, 18): 'C',    # $55,000
    (20, 6): 'C',     # 90 degrees
    (21, 3): 'C',     # 55,000 units
    (21, 5): 'D',     # 80%
    (22, 33): 'D',    # $140,000
    (22, 36): 'B',    # $8,500
    (22, 37): 'C',    # $41,000
    (22, 38): 'A',    # $22,000
    (22, 41): 'A',    # $46,500
    (22, 45): 'C',    # $213,000
}

# Question headings the extractor cut short, or made a duplicate of the body.
TITLE_OVERRIDE = {
    (14, 1): 'Budgeted production units spreadsheet',
    (14, 3): 'Spreadsheet formulas for contribution',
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
        body = wrap_tables(ov if ov is not None else inner(chunks))
        if ov is not None:
            # Extract title from the override body's first sentence when raw
            # blocks are unfaithful (e.g. only figures/bullets)
            m = re.search(r'<p[^>]*>(.*?)</p>', body, re.S)
            if m:
                first = re.sub(r'<[^>]+>', '', m.group(1)).strip()
                first = re.sub(r'\s+', ' ', first)
                title = first[:150] if len(first) > 150 else first
                if first:
                    title = title + '…' if len(first) >= 150 else title
        title = TITLE_OVERRIDE.get((ci, q['num']), title)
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
body{margin:0;color:#e8e8ee;background:#000;
  font-family:'Roboto',system-ui,-apple-system,'Segoe UI',sans-serif;
  -webkit-font-smoothing:antialiased;font-size:16px;line-height:1.62}
/* the page glow is painted once on a fixed layer: background-attachment:fixed
   repaints the whole viewport on every scroll frame and is the main source of
   scroll jank on desktop browsers */
body::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;
  background:
    radial-gradient(900px 520px at 6% -10%,rgba(224,27,46,.10),transparent 62%),
    radial-gradient(760px 540px at 102% 2%,rgba(255,80,120,.07),transparent 60%),
    radial-gradient(760px 640px at 44% 108%,rgba(96,124,255,.05),transparent 62%)}
a{color:inherit;text-decoration:none}
img{max-width:100%;display:block}

/* ---------- home ---------- */
/* near-black warm base; no grey lift and no white spotlight */
.home{position:relative;min-height:100vh;color:#f4f4f5;overflow:hidden;
  background:radial-gradient(120% 90% at 50% 0%,#110a0c 0%,#090708 50%,#050506 100%)}
/* two slow red aurora bands drawn as gradients: filter:blur() on these full-width
   blobs forced a full re-rasterise on every scroll frame */
.aura{position:absolute;inset:-12%;pointer-events:none;overflow:hidden}
.aura span{position:absolute;display:block;border-radius:50%;opacity:.46;
  animation:drift 42s ease-in-out infinite alternate}
.aura span:nth-child(1){width:86vw;height:36vw;top:2%;left:-24%;
  background:radial-gradient(ellipse closest-side,rgba(186,20,44,.55),rgba(110,10,24,.26) 48%,transparent 80%)}
.aura span:nth-child(2){width:70vw;height:32vw;top:40%;right:-22%;opacity:.36;animation-delay:-21s;
  background:radial-gradient(ellipse closest-side,rgba(132,12,30,.5),rgba(64,6,14,.22) 50%,transparent 80%)}
@keyframes drift{from{transform:translate3d(-4%,0,0) rotate(-7deg) scale(1)}
  to{transform:translate3d(8%,5%,0) rotate(5deg) scale(1.14)}}
.grain{position:absolute;inset:0;pointer-events:none;opacity:.16;
  background-image:radial-gradient(rgba(255,255,255,.14) 1px,transparent 1px);
  background-size:3px 3px}
.wrap{position:relative;z-index:2;max-width:1120px;margin:0 auto;padding:0 24px}

/* desktop hero: title block left, action cards right (goal, continue, PDF) */
.hero{padding:30px 0 20px;display:grid;grid-template-columns:minmax(0,1.12fr) minmax(320px,390px);
  column-gap:46px;align-items:center}
.hero-main{display:flex;flex-direction:column;gap:12px;min-width:0}
.hero-side{display:flex;flex-direction:column;gap:14px;min-width:0}
.hero-side > *{min-width:0}
.hero-side .cont,.hero-side .goal{margin:0}
.hero-side .cont .go{display:none}
.hero h1{margin:0;font-weight:700;letter-spacing:-.045em;line-height:.94;
  font-size:clamp(38px,5.4vw,72px)}
.hero h1 .out{color:transparent;-webkit-text-stroke:1.5px rgba(255,255,255,.7)}
.hero h1 em{font-style:normal;color:var(--red-2)}
.hero .sub{max-width:560px;color:#dcdce4;font-size:15px;line-height:1.55;margin:0}
.credit{display:flex;align-items:center;gap:14px;margin-top:1px;flex-wrap:wrap}
.credit .label{font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:#f0b3ba}
.credit .name{font-size:clamp(22px,3.4vw,34px);font-weight:700;letter-spacing:.06em;
  color:#fff}
.credit .name b{color:var(--red-2);font-weight:700}
.cta{display:flex;gap:12px;flex-wrap:wrap;margin-top:4px}
.btn{display:inline-flex;align-items:center;gap:10px;padding:14px 22px;border-radius:999px;
  font-size:14px;font-weight:500;letter-spacing:.01em;border:1px solid transparent;
  transition:transform .35s var(--ease),background .35s var(--ease),border-color .35s var(--ease),
    box-shadow .35s var(--ease),color .35s var(--ease)}
.btn svg{width:16px;height:16px;flex:none}
.btn-primary{background:var(--red);color:#fff;box-shadow:0 12px 40px -14px rgba(224,27,46,.9)}
.btn-primary:hover{background:var(--red-2);transform:translateY(-2px)}
.btn-ghost{border-color:rgba(255,255,255,.18);color:#ececf0;background:rgba(255,255,255,.02)}
.btn-ghost:hover{border-color:rgba(255,255,255,.4);transform:translateY(-2px)}

.chapters{padding:26px 0 54px}
.chapters-head{display:flex;align-items:center;justify-content:space-between;gap:16px;
  border-top:1px solid rgba(255,110,125,.24);padding-top:24px;margin-bottom:22px;flex-wrap:wrap}
.chapters-head h2{margin:0;display:inline-flex;align-items:center;gap:10px;font-size:12px;
  letter-spacing:.22em;text-transform:uppercase;color:#ffd0d5;font-weight:600}
.sec-no{display:inline-flex;align-items:center;justify-content:center;min-width:28px;height:21px;
  padding:0 8px;border-radius:999px;font-size:10px;letter-spacing:.06em;font-weight:700;
  color:#fff;font-variant-numeric:tabular-nums;
  background:linear-gradient(180deg,#ff3347,#c8121f);box-shadow:0 8px 20px -12px rgba(224,27,46,.9)}
.chapters-head .count{font-size:11.5px;letter-spacing:.04em;color:#b9b9c2}
.ch-filters{display:flex;flex-wrap:wrap;gap:8px;margin:-4px 0 18px}
.ch-filter{display:inline-flex;align-items:center;gap:7px;padding:8px 13px;border-radius:999px;
  border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.04);color:#d6d6de;
  font:inherit;font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;cursor:pointer;
  transition:border-color .3s var(--ease),background .3s var(--ease),color .3s var(--ease)}
.ch-filter:hover{border-color:rgba(255,51,71,.5);color:#fff}
.ch-filter.on{border-color:rgba(255,51,71,.65);background:rgba(224,27,46,.2);color:#fff}
.ch-filter b{font-size:11.5px;font-weight:700;letter-spacing:.02em;color:#fff;font-variant-numeric:tabular-nums}
.ch-filter.on b{color:#ffd4d8}
.card.is-hidden{display:none}
.filter-empty{margin:0;padding:22px;border:1px dashed rgba(255,255,255,.14);border-radius:18px;
  text-align:center;font-size:13px;color:#b9b9c2}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(226px,1fr));gap:14px}
.card{position:relative;display:flex;flex-direction:column;gap:10px;padding:22px 22px 20px;
  min-height:172px;
  border:1px solid rgba(255,255,255,.12);border-radius:22px;background:
    linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.012));
  transition:transform .4s var(--ease),border-color .4s var(--ease),background .4s var(--ease)}
.card::before{content:"";position:absolute;left:0;right:0;top:0;height:2px;z-index:2;pointer-events:none;
  background:linear-gradient(90deg,transparent,#ff3347 28%,#ff8e9a 50%,#ff3347 72%,transparent);
  transform:scaleX(0);transition:transform .45s var(--ease)}
.card::after{content:"";position:absolute;inset:0;border-radius:22px;pointer-events:none;
  background:radial-gradient(150px 100px at 100% 0,rgba(224,27,46,.32),transparent 70%);
  opacity:0;transition:opacity .4s var(--ease)}
.card:hover{transform:translateY(-4px);border-color:rgba(224,27,46,.5)}
.card:hover::before{transform:scaleX(1)}
.card:hover::after{opacity:1}
.card .top{display:flex;align-items:center;justify-content:space-between;gap:10px}
.card .no{display:inline-flex;align-items:center;height:24px;padding:0 9px;border-radius:999px;
  border:1px solid rgba(255,110,125,.28);background:rgba(224,27,46,.10);
  font-size:10.5px;font-weight:700;letter-spacing:.12em;color:#ffb3bb;font-variant-numeric:tabular-nums}
.card .qn{font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:#b9b9c2}
.card h3{margin:0;font-size:17px;font-weight:600;line-height:1.34;letter-spacing:-.015em;
  color:#f6f6f8}
.card .arrow{margin-top:auto;display:flex;align-items:center;gap:8px;font-size:10.5px;
  letter-spacing:.14em;text-transform:uppercase;color:#cfcfd8;
  transition:color .35s var(--ease),gap .35s var(--ease)}
.card .arrow svg{width:13px;height:13px;flex:none}
.card:hover .arrow{color:#fff;gap:12px}
.card-line{position:absolute;left:0;right:0;bottom:0;height:2px;z-index:2;
  background:rgba(255,255,255,.05);pointer-events:none;overflow:hidden}
.card-line i{display:block;height:100%;width:calc(var(--p,0) * 1%);
  background:linear-gradient(90deg,#ff3347,#ff8e9a);box-shadow:0 0 10px rgba(255,51,71,.55);
  transition:width .5s var(--ease)}

footer.site{padding:30px 0 42px;border-top:1px solid rgba(255,255,255,.1);
  display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;
  font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:#71717a}
footer.site b{color:#e6e6ea;letter-spacing:.2em}

/* ---------- chapter pages ---------- */
.page{display:none;background:transparent}
.page.active{display:block}
.bar{position:sticky;top:0;z-index:20;
  background:rgba(8,8,10,.93);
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
  background:linear-gradient(180deg,rgba(255,255,255,.062),rgba(255,255,255,.018));
  box-shadow:0 1px 0 rgba(255,255,255,.08) inset,0 26px 56px -40px #000}
.chapter .no{font-size:12px;font-weight:700;letter-spacing:.2em;color:var(--red);
  text-transform:uppercase}
.chapter h1{margin:12px 0 0;font-size:clamp(28px,4.6vw,42px);line-height:1.12;
  letter-spacing:-.025em;font-weight:700;color:#fff}
.chapter .lede{margin:14px 0 0;color:#8b8b94;font-size:14px}

.q{padding:24px 26px;margin-bottom:12px;border:1px solid rgba(255,255,255,.09);
  border-radius:22px;
  background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.015));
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

/* compact spreadsheet grid: four columns that still fit a phone */
.sheet-table{table-layout:fixed}
.sheet-table th,.sheet-table td{padding:6px 7px;font-size:12.5px}
.sheet-table th span{display:block;margin-top:2px;font-size:10px;font-weight:400;
  letter-spacing:.1em;text-transform:uppercase;color:#8a8a93}
.sheet-table td:first-child,.sheet-table th:first-child{width:42%}
.sheet-table td:last-child,.sheet-table th:last-child{text-align:center}
.sheet-table .sheet-blank{color:#8a8a93;text-align:center}

/* scroll container so wide tables never push the page sideways */
.table-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:10px 0 14px;
  max-width:100%}
.table-scroll>table{margin-top:0;margin-bottom:0}

.abac-table{margin:6px auto 6px;width:auto;min-width:440px}
.abac-table th{font-size:12.5px;letter-spacing:.14em;text-transform:uppercase;
  color:#dcdce3;border-bottom:2px solid rgba(255,255,255,.22)}
.abac-table td{padding:9px 12px;font-size:13.5px;line-height:1.5;color:#cfcfd7}
.abac-table .green-cell{background:#4ade80!important;color:#052e16!important;font-weight:600}

/* True/False clickable tables */
.tf-table th,.tf-table td{border:1px solid rgba(255,255,255,.18);padding:7px 10px;text-align:center;font-variant-numeric:tabular-nums}
.tf-table th{background:rgba(255,255,255,.05);font-weight:500;color:#dcdce3;border-bottom:1px solid rgba(255,255,255,.22)}
.tf-table td{text-align:left}
.tf-table td:first-child{text-align:left}
.tf-cell{cursor:pointer;text-align:center;transition:background .2s}
.tf-cell:hover{background:rgba(255,255,255,.1)}
.tf-cell.tf-ok{background:rgba(34,197,94,.28);color:#dcfce7;border-color:rgba(34,197,94,.55)}
.tf-cell.tf-ok::after{content:"\2713";font-size:14px;color:#fff}
.tf-cell.tf-no{background:rgba(224,27,46,.22);color:#ff9aa5;border-color:rgba(224,27,46,.55)}
.tf-cell.tf-no::after{content:"\2717";font-size:14px;color:#fff}
/* clickable option rows inside fixed tables */
.q.pick table.fixed-table tr.opt-row{cursor:pointer;transition:background .2s}
.q.pick table.fixed-table tr.opt-row:hover td{background:rgba(255,255,255,.08)}
.q.pick table.fixed-table tr.opt-row.is-correct td{background:rgba(34,197,94,.18);color:#dcfce7}
.q.pick table.fixed-table tr.opt-row.is-wrong td{background:rgba(224,27,46,.14);color:#ffd9dd}
.q.pick table.fixed-table tr.opt-row.is-correct td:first-child::after{content:" \2713";color:#4ade80;font-weight:700}
.q.pick table.fixed-table tr.opt-row.is-wrong td:first-child::after{content:" \2715";color:#ff5c6c;font-weight:700}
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
/* held open with a soft shimmer while questions-images.json downloads */
figure.fig.is-loading{min-height:180px;position:relative}
/* the 1x1 placeholder must not stretch the white card while the data is in flight */
figure.fig.is-loading img{width:1px;height:1px;opacity:0}
figure.fig.is-loading::after{content:"";position:absolute;inset:10px;border-radius:9px;
  background:linear-gradient(100deg,#f2f2f5 20%,#e0e0e8 38%,#f2f2f5 56%);
  background-size:220% 100%;animation:figShimmer 1.4s linear infinite}
img.fig.is-loading{height:180px;object-fit:cover;border-radius:12px;
  background:linear-gradient(100deg,rgba(255,255,255,.05) 20%,rgba(255,255,255,.11) 38%,rgba(255,255,255,.05) 56%);
  background-size:220% 100%;animation:figShimmer 1.4s linear infinite}
@keyframes figShimmer{from{background-position:120% 50%}to{background-position:-120% 50%}}
figure.fig-table,figure.fig-block{border-color:rgba(255,255,255,.14)}
.q-meta{color:#9a9aa2;font-size:11px;letter-spacing:.12em;text-transform:uppercase;
  padding-left:48px;margin-top:16px}
.q.bare .q-head{display:none}
.q.bare .q-body{padding-left:0}
.q.bare .q-meta{padding-left:0}

/* ---------- fancy layers ---------- */
.topbar{position:relative;z-index:3;padding:18px 0 0}
.topbar-in{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{display:inline-flex;align-items:center;gap:11px;font-size:12px;font-weight:700;
  letter-spacing:.26em;text-transform:uppercase;color:#f2f2f4;white-space:nowrap}
.brand-sub{color:#c6c6ce;font-weight:400;letter-spacing:.2em}
.brand-txt{font-size:10px;letter-spacing:.28em;color:#f2f2f6;font-weight:600}
/* MEOW wordmark: red O and a short red rule; on hover the rule fills and the
   letters lift in a short wave. Transitions only: nothing runs at rest. */
.brand-name{position:relative;display:inline-flex;align-items:baseline;letter-spacing:.02em;
  font-size:clamp(18px,2vw,22px);font-weight:700;line-height:1;padding-bottom:4px}
.brand-name::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;border-radius:2px;
  background:linear-gradient(90deg,#ff3347,#ff8e9a 45%,rgba(255,142,154,0));
  transform:scaleX(.42);transform-origin:0 50%;transition:transform .4s var(--ease)}
.brand-name b{display:inline-block;padding:0 .05em;font-weight:700;color:#fff;
  transition:transform .32s var(--ease),color .32s var(--ease)}
.brand-name b:nth-child(3){color:#ff4d5e;text-shadow:0 0 16px rgba(255,51,71,.55)}
.brand:hover .brand-name::after{transform:scaleX(1)}
.brand:hover .brand-name b{transform:translateY(-2px)}
.brand:hover .brand-name b:nth-child(2){transition-delay:.04s}
.brand:hover .brand-name b:nth-child(3){transition-delay:.08s}
.brand:hover .brand-name b:nth-child(4){transition-delay:.12s}
.hud{display:flex;align-items:center;justify-content:flex-end;gap:14px;flex-wrap:wrap}
.pill{display:inline-flex;align-items:center;gap:8px;padding:7px 13px;border-radius:999px;
  border:1px solid rgba(255,255,255,.18);background:rgba(255,255,255,.06);
  font-size:10.5px;letter-spacing:.18em;text-transform:uppercase;color:#e2e2ea;
  white-space:nowrap;
  transition:border-color .35s var(--ease),color .35s var(--ease)}
.pill b{color:#fff;letter-spacing:.2em}
.pill:hover{border-color:rgba(224,27,46,.5);color:#dcdce0}

.hero{padding:28px 0 18px}
.credit .name{display:inline-flex;gap:.02em;letter-spacing:.02em}
.credit .name b{display:inline-block;color:#fff;font-weight:700;
  animation:float 5s var(--ease) infinite}
.credit .name b:nth-child(1){color:var(--red-2)}
.credit .name b:nth-child(2){animation-delay:.14s}
.credit .name b:nth-child(3){animation-delay:.28s}
.credit .name b:nth-child(4){color:var(--red-2);animation-delay:.42s}
@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}

.stat{display:inline-flex;align-items:baseline;gap:7px;flex:none;min-width:0;padding:0;
  border:0;border-radius:0;background:none;box-shadow:none}
.stat + .stat{padding-left:14px;border-left:1px solid rgba(255,255,255,.12)}
.stat b{display:inline;font-size:24px;font-weight:700;letter-spacing:-.04em;color:#fff;
  line-height:1;font-variant-numeric:tabular-nums;transition:color .3s var(--ease)}
.stat span{display:inline;margin:0;font-size:9.5px;letter-spacing:.18em;
  text-transform:uppercase;color:#b9b9c2}
.stat:hover b{color:#ff8e9a}

.marquee{position:relative;z-index:2;margin:6px -24px 0;overflow:hidden;
  border-top:1px solid rgba(255,110,125,.2);border-bottom:1px solid rgba(255,110,125,.2);
  background:rgba(224,27,46,.07);
  -webkit-mask-image:linear-gradient(90deg,transparent,#000 8%,#000 92%,transparent);
  mask-image:linear-gradient(90deg,transparent,#000 8%,#000 92%,transparent)}
.marquee-track{display:flex;width:max-content;animation:slide 52s linear infinite}
.marquee:hover .marquee-track{animation-play-state:paused}
.marquee span{display:inline-flex;align-items:center;gap:12px;padding:12px 20px;
  font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:#dcdce4;white-space:nowrap}
.marquee span::after{content:"";width:4px;height:4px;border-radius:50%;background:rgba(224,27,46,.85)}
@keyframes slide{from{transform:translate3d(0,0,0)}to{transform:translate3d(-50%,0,0)}}

.card{overflow:hidden;animation:cardIn .7s var(--ease) backwards;
  animation-delay:calc(var(--i,0) * 28ms)}
@keyframes cardIn{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
.card .wm{position:absolute;right:8px;bottom:2px;font-size:82px;font-weight:700;line-height:1;
  letter-spacing:-.07em;color:rgba(255,110,125,.07);pointer-events:none}
.card .shade{position:absolute;inset:0;border-radius:22px;pointer-events:none;
  background:linear-gradient(115deg,transparent 32%,rgba(255,255,255,.09) 48%,transparent 64%);
  transform:translateX(-120%);transition:transform .95s var(--ease)}
.card:hover .shade{transform:translateX(120%)}

footer.site{display:block;padding:44px 0 56px;text-align:center;border-top:0}
.credits-big{position:relative;overflow:hidden;isolation:isolate;
  display:flex;flex-direction:column;align-items:center;gap:12px;
  padding:46px 28px 40px;border-radius:30px;
  border:1px solid rgba(255,255,255,.24);
  background:radial-gradient(130% 150% at 50% -25%,rgba(255,51,71,.32),transparent 62%),
    radial-gradient(90% 100% at 105% 120%,rgba(96,124,255,.16),transparent 62%),
    linear-gradient(165deg,rgba(255,255,255,.15),rgba(255,255,255,.035) 46%,rgba(224,27,46,.08));
  box-shadow:0 1px 0 rgba(255,255,255,.42) inset,0 -1px 0 rgba(255,255,255,.08) inset,
    0 40px 90px -46px rgba(224,27,46,.75),0 26px 60px -44px #000;
  transition:transform .6s var(--ease),box-shadow .6s var(--ease),border-color .6s var(--ease)}
.credits-big:hover{transform:translateY(-4px);border-color:rgba(255,255,255,.4);
  box-shadow:0 1px 0 rgba(255,255,255,.5) inset,0 -1px 0 rgba(255,255,255,.1) inset,
    0 50px 110px -46px rgba(224,27,46,.9),0 30px 70px -44px #000}
.credits-big::before{content:"";position:absolute;width:72%;aspect-ratio:1;left:50%;top:-44%;
  transform:translateX(-50%);border-radius:50%;z-index:-1;
  background:radial-gradient(circle,rgba(255,51,71,.4),rgba(255,51,71,.08) 46%,transparent 68%);
  animation:creditGlow 9s var(--ease) infinite alternate}
.credits-big::after{content:"";position:absolute;inset:-30% -12%;pointer-events:none;z-index:1;
  background:linear-gradient(115deg,transparent 40%,rgba(255,255,255,.18) 50%,transparent 60%);
  transform:translateX(-70%) rotate(5deg)}
.credits-big .cb-label{position:relative;z-index:2;padding:7px 16px;border-radius:999px;
  border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.07);
  font-size:10.5px;letter-spacing:.32em;text-transform:uppercase;color:#e6d6d8;
  box-shadow:0 1px 0 rgba(255,255,255,.25) inset;backdrop-filter:blur(10px)}
.credits-big .cb-name{position:relative;z-index:2;display:flex;gap:.13em;
  font-size:clamp(50px,10vw,92px);font-weight:700;line-height:1;
  filter:drop-shadow(0 18px 46px rgba(224,27,46,.55));
  animation:creditBob 6s var(--ease) infinite}
.credits-big .cb-name b{display:inline-block;font-weight:inherit;
  background:linear-gradient(100deg,#fff 6%,#ffcfd5 24%,#ff3347 46%,#fff 64%,#ff8e9a 82%,#fff 98%);
  background-size:300% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;
  -webkit-text-fill-color:transparent;
  transition:background-position .6s var(--ease)}
.credits-big:hover .cb-name b{background-position:62% 50%}
@keyframes letterSheen{from{background-position:0% 50%}to{background-position:300% 50%}}
@keyframes letterWave{0%,100%{transform:translateY(0)}
  30%{transform:translateY(-11px)}
  62%{transform:translateY(4px)}}
.credits-big .cb-note{position:relative;z-index:2;font-size:10.5px;letter-spacing:.24em;
  text-transform:uppercase;color:#f0e0e4}
@keyframes creditGlow{from{transform:translateX(-50%) scale(.92);opacity:.65}
  to{transform:translateX(-50%) scale(1.12);opacity:1}}
@keyframes creditSweep{0%,62%{transform:translateX(-70%) rotate(5deg)}
  100%{transform:translateX(70%) rotate(5deg)}}
@keyframes creditBob{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}
.credits-big .sparkles{position:absolute;inset:0;pointer-events:none;z-index:3}
.credits-big .sparkles i{position:absolute;width:12px;height:12px;opacity:0;
  background:radial-gradient(circle,#fff 0 26%,rgba(255,232,235,.75) 44%,transparent 72%);
  clip-path:polygon(50% 0,57% 43%,100% 50%,57% 57%,50% 100%,43% 57%,0 50%,43% 43%);
  filter:drop-shadow(0 0 6px rgba(255,255,255,.85));
  animation:twinkle 3.8s var(--ease) infinite,starDrift 12s ease-in-out infinite}
@keyframes starDrift{0%{translate:0 0}
  33%{translate:var(--dx,10px) var(--dy,-14px)}
  66%{translate:calc(var(--dx,10px) * -1) calc(var(--dy,-14px) * .6)}
  100%{translate:0 0}}
.credits-big .sparkles i:nth-child(1){left:8%;top:22%;--dx:16px;--dy:-18px;animation-delay:.1s,0s;animation-duration:3.8s,13s}
.credits-big .sparkles i:nth-child(2){left:18%;top:66%;width:8px;height:8px;--dx:-12px;--dy:-22px;animation-delay:1.4s,1.2s;animation-duration:4.2s,16s}
.credits-big .sparkles i:nth-child(3){left:29%;top:32%;width:15px;height:15px;--dx:22px;--dy:14px;animation-delay:.7s,2.4s;animation-duration:3.4s,11s}
.credits-big .sparkles i:nth-child(4){left:38%;top:78%;width:9px;height:9px;--dx:-18px;--dy:-26px;animation-delay:2.3s,.6s;animation-duration:4.6s,15s}
.credits-big .sparkles i:nth-child(5){left:47%;top:18%;width:7px;height:7px;--dx:14px;--dy:-12px;animation-delay:1.9s,3.1s;animation-duration:3.6s,12.5s}
.credits-big .sparkles i:nth-child(6){left:56%;top:70%;width:11px;height:11px;--dx:-20px;--dy:-16px;animation-delay:.5s,1.8s;animation-duration:4s,14s}
.credits-big .sparkles i:nth-child(7){left:64%;top:26%;width:16px;height:16px;--dx:18px;--dy:20px;animation-delay:2.7s,.3s;animation-duration:3.2s,10.5s}
.credits-big .sparkles i:nth-child(8){left:73%;top:60%;width:8px;height:8px;--dx:-14px;--dy:-24px;animation-delay:1.1s,2.9s;animation-duration:4.4s,17s}
.credits-big .sparkles i:nth-child(9){left:82%;top:38%;width:12px;height:12px;--dx:20px;--dy:-14px;animation-delay:3.1s,1.5s;animation-duration:3.9s,12s}
.credits-big .sparkles i:nth-child(10){left:90%;top:72%;width:7px;height:7px;--dx:-16px;--dy:-20px;animation-delay:1.7s,.9s;animation-duration:4.8s,15.5s}
.credits-big .sparkles i:nth-child(11){left:12%;top:44%;width:6px;height:6px;--dx:12px;--dy:-16px;animation-delay:2.1s,3.6s;animation-duration:3.5s,13.5s}
.credits-big .sparkles i:nth-child(12){left:87%;top:18%;width:10px;height:10px;--dx:-22px;--dy:-10px;animation-delay:.9s,2.2s;animation-duration:4.1s,11.5s}
/* only the first four stars animate; the rest stay as still points of light */
.credits-big .sparkles i:nth-child(n+5){animation:none;opacity:.32;translate:0 0}
.credits-big .sparkles i:nth-child(3),
.credits-big .sparkles i:nth-child(7){background:radial-gradient(circle,#ffd7dc 0 26%,rgba(255,51,71,.55) 44%,transparent 72%);
  filter:drop-shadow(0 0 8px rgba(255,51,71,.75))}
@keyframes twinkle{0%,100%{opacity:0;transform:scale(.35) rotate(0deg)}
  35%{opacity:1;transform:scale(1.05) rotate(45deg)}
  60%{opacity:.75;transform:scale(.8) rotate(90deg)}
  80%{opacity:0;transform:scale(.4) rotate(120deg)}}
.credits-big .cb-aurora{position:absolute;inset:-45%;z-index:0;pointer-events:none;
  background:conic-gradient(from 0deg,rgba(255,51,71,.55),rgba(96,124,255,.32) 28%,
    rgba(255,186,92,.26) 52%,rgba(255,51,71,.42) 74%,rgba(96,124,255,.3));
  filter:blur(52px);opacity:.6}
.credits-big:hover .cb-aurora{opacity:.85}
.credits-big .cb-ring{position:absolute;inset:0;z-index:5;border-radius:30px;padding:1.5px;
  pointer-events:none;
  background:conic-gradient(from 0deg,transparent 0 60%,rgba(255,51,71,.9) 74%,
    rgba(255,228,232,.95) 81%,transparent 90%);
  -webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);
  -webkit-mask-composite:xor;
  mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);
  mask-composite:exclude}
@keyframes ringSpin{to{transform:rotate(1turn)}}
@keyframes auroraSpin{0%{transform:rotate(0deg) scale(.9)}
  50%{transform:rotate(180deg) scale(1.1)}
  100%{transform:rotate(360deg) scale(.9)}}
.credits-big .cb-dust{position:absolute;inset:0;z-index:3;border-radius:inherit;
  overflow:hidden;pointer-events:none}
.credits-big .cb-dust i{position:absolute;bottom:-8px;width:5px;height:5px;border-radius:50%;
  background:radial-gradient(circle,#fff,rgba(255,214,220,.9) 46%,transparent 72%);
  box-shadow:0 0 8px rgba(255,120,135,.9),0 0 18px rgba(255,51,71,.55);
  opacity:0;animation:dustRise 7.5s linear infinite}
.credits-big .cb-dust i:nth-child(1){left:6%;--dx:22px;animation-delay:.2s}
.credits-big .cb-dust i:nth-child(2){left:15%;--dx:-14px;width:4px;height:4px;animation-delay:2.6s}
.credits-big .cb-dust i:nth-child(3){left:24%;--dx:18px;animation-delay:4.1s}
.credits-big .cb-dust i:nth-child(4){left:33%;--dx:-20px;width:3px;height:3px;animation-delay:1.3s}
.credits-big .cb-dust i:nth-child(5){left:42%;--dx:12px;width:6px;height:6px;animation-delay:5.2s}
.credits-big .cb-dust i:nth-child(6){left:52%;--dx:-18px;animation-delay:3.4s}
.credits-big .cb-dust i:nth-child(7){left:61%;--dx:24px;width:4px;height:4px;animation-delay:.9s}
.credits-big .cb-dust i:nth-child(8){left:70%;--dx:-12px;animation-delay:6s}
.credits-big .cb-dust i:nth-child(9){left:79%;--dx:16px;width:3px;height:3px;animation-delay:2s}
.credits-big .cb-dust i:nth-child(10){left:88%;--dx:-22px;width:6px;height:6px;animation-delay:4.7s}
.credits-big .cb-dust i:nth-child(11){left:94%;--dx:10px;animation-delay:1.7s}
/* rising motes are capped at three so the card stops layering eleven of them */
.credits-big .cb-dust i:nth-child(n+4){animation:none}
@keyframes dustRise{0%{opacity:0;transform:translate3d(0,0,0) scale(.5)}
  14%{opacity:1}
  70%{opacity:.85}
  100%{opacity:0;transform:translate3d(var(--dx,10px),-210px,0) scale(1.25)}}
.credits-big .ig-link{position:relative;z-index:4;margin-top:10px;display:inline-flex;
  align-items:center;gap:11px;padding:8px 18px 8px 9px;border-radius:999px;text-decoration:none;
  border:1px solid rgba(255,51,71,.55);
  background:linear-gradient(120deg,rgba(224,27,46,.16),rgba(255,255,255,.05));
  box-shadow:0 0 0 4px rgba(224,27,46,.07),0 1px 0 rgba(255,255,255,.25) inset,
    0 18px 42px -26px rgba(224,27,46,.95);
  transition:transform .45s var(--ease),border-color .45s,box-shadow .45s,background .45s}
.credits-big .ig-link:hover{transform:translateY(-3px) scale(1.03);border-color:rgba(255,51,71,.95);
  background:linear-gradient(120deg,rgba(224,27,46,.32),rgba(255,51,71,.12));
  box-shadow:0 0 0 6px rgba(224,27,46,.13),0 1px 0 rgba(255,255,255,.32) inset,
    0 24px 56px -22px rgba(255,51,71,1)}
.credits-big .ig-ic{position:relative;flex:none;width:38px;height:38px;border-radius:50%;
  display:grid;place-items:center;color:#ff5567;
  border:1.5px solid rgba(255,51,71,.85);background:rgba(224,27,46,.14);
  animation:igPulse 3.2s var(--ease) infinite}
.credits-big .ig-ic::before{content:"";position:absolute;inset:-5px;border-radius:50%;
  background:conic-gradient(from 0deg,transparent 0 58%,rgba(255,51,71,.95) 78%,transparent 92%);
  -webkit-mask:radial-gradient(farthest-side,transparent calc(100% - 2px),#000 calc(100% - 1px));
  mask:radial-gradient(farthest-side,transparent calc(100% - 2px),#000 calc(100% - 1px))}
.credits-big .ig-ic svg{width:19px;height:19px;position:relative;z-index:1}
.credits-big .ig-txt{font-size:11px;letter-spacing:.24em;text-transform:uppercase;
  font-weight:600;color:#f3dfe2;transition:color .35s}
.credits-big .ig-link:hover .ig-txt{color:#fff}
@keyframes igPulse{0%,100%{box-shadow:0 0 14px rgba(224,27,46,.45),0 0 0 3px rgba(255,51,71,.08) inset}
  50%{box-shadow:0 0 27px rgba(255,51,71,.85),0 0 0 3px rgba(255,51,71,.2) inset}}
.foot-row{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;
  margin-top:22px;font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#b8b8c2}

.minibar{position:fixed;top:0;left:0;right:0;z-index:55;pointer-events:none;
  background:rgba(9,7,8,.9);border-bottom:1px solid rgba(255,110,125,.18);
  transform:translate3d(0,-102%,0);opacity:0;
  transition:transform .4s var(--ease),opacity .3s var(--ease)}
.minibar.on{transform:none;opacity:1}
.minibar-in{max-width:1080px;margin:0 auto;padding:11px 24px;display:flex;align-items:center;
  justify-content:space-between;gap:16px}
.minibar-brand{display:inline-flex;align-items:center;gap:9px;font-size:11px;font-weight:600;
  letter-spacing:.2em;text-transform:uppercase;color:#f2f2f6;white-space:nowrap}
.minibar-brand em{font-style:normal;color:#ff3347;font-weight:700}
.mb-dot{width:7px;height:7px;border-radius:50%;background:var(--red-2);flex:none;
  box-shadow:0 0 10px rgba(255,51,71,.8)}
.minibar-stat{display:inline-flex;align-items:baseline;gap:8px;font-size:10.5px;
  letter-spacing:.12em;text-transform:uppercase;color:#a9a9b4;white-space:nowrap}
.minibar-stat b{color:#fff;font-size:12.5px;letter-spacing:.04em;font-variant-numeric:tabular-nums}
.minibar-bar{position:absolute;left:0;right:0;bottom:-1px;height:2px;
  background:rgba(255,255,255,.05);overflow:hidden}
.minibar-bar i{display:block;height:100%;width:calc(var(--p,0) * 1%);
  background:linear-gradient(90deg,var(--red),var(--red-2));transition:width .5s var(--ease)}
.progress{position:fixed;top:0;left:0;height:2px;width:100%;z-index:60;
  transform:scaleX(0);transform-origin:0 50%;will-change:transform;
  background:linear-gradient(90deg,var(--red),var(--red-2));
  box-shadow:0 0 14px rgba(224,27,46,.55)}
.totop{position:fixed;right:22px;bottom:24px;z-index:50;width:46px;height:46px;border-radius:50%;
  border:1px solid rgba(255,255,255,.16);background:rgba(16,16,20,.86);
  color:#dcdce3;display:grid;place-items:center;
  cursor:pointer;box-shadow:0 1px 0 rgba(255,255,255,.08) inset,0 14px 32px -18px #000;
  opacity:0;pointer-events:none;transform:translateY(10px);
  transition:opacity .35s var(--ease),transform .35s var(--ease),border-color .35s,color .35s}
.totop.on{opacity:1;pointer-events:auto;transform:none}
.totop:hover{border-color:var(--red);color:var(--red)}
.totop svg{width:16px;height:16px}
.bar-right{display:flex;align-items:center;gap:12px;min-width:0}
.txt-ctl{display:inline-flex;align-items:center;gap:2px;padding:3px;border-radius:999px;flex:none;
  border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.04)}
.ts-dec,.ts-inc{appearance:none;-webkit-appearance:none;border:0;background:none;color:#e4e4ea;
  font:inherit;font-size:12px;font-weight:600;line-height:1;min-width:32px;height:32px;border-radius:999px;
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center;
  transition:background .25s var(--ease),color .25s var(--ease),opacity .25s var(--ease)}
.ts-dec:hover:not(:disabled),.ts-inc:hover:not(:disabled){background:rgba(224,27,46,.22);color:#fff}
.ts-dec:focus-visible,.ts-inc:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:2px}
.ts-dec:disabled,.ts-inc:disabled{opacity:.32;cursor:default}

.q{position:relative;scroll-margin-top:78px}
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
.kchip:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:2px}

/* question briefly highlighted when reached from an answer-key chip */
.q.flash{animation:qFlash 1.8s var(--ease)}
@keyframes qFlash{
  0%,100%{box-shadow:0 1px 0 rgba(255,255,255,.06) inset,0 20px 44px -36px #000}
  18%,62%{box-shadow:0 0 0 2px rgba(255,51,71,.55),0 0 38px -12px rgba(255,51,71,.6)}
}
.key-note{margin:14px 0 0;font-size:11px;line-height:1.65;color:#7c7c84}

/* ---------- home flourish ---------- */
.home::after{content:"";position:absolute;inset:0;pointer-events:none;z-index:1;
  background-image:radial-gradient(rgba(255,150,160,.16) 1px,transparent 1px);
  background-size:34px 34px;
  -webkit-mask-image:radial-gradient(130% 85% at 50% 0,#000 6%,transparent 68%);
  mask-image:radial-gradient(130% 85% at 50% 0,#000 6%,transparent 68%)}
.hero h1 em{background:linear-gradient(100deg,#ff3347,#ff8e9a,#e01b2e,#ff3347);
  background-size:300% 100%;-webkit-background-clip:text;background-clip:text;
  color:transparent;-webkit-text-fill-color:transparent}
.hero{position:relative}
.hero > *{position:relative;z-index:1}
.cta .btn-ghost{border-color:rgba(255,255,255,.24)}
.cta .btn-ghost:hover{border-color:rgba(255,51,71,.55);color:#fff}

/* ---------- iOS glass pass ---------- */
/* chips keep a soft frosted look; the 26 chapter cards use a much lighter blur
   so they stay cheap to paint on phones */
.home .card{
  background:linear-gradient(180deg,rgba(255,255,255,.11),rgba(255,51,71,.065));
  border-color:rgba(255,255,255,.22);
  -webkit-backdrop-filter:blur(10px) saturate(140%);backdrop-filter:blur(10px) saturate(140%);
  box-shadow:0 1px 0 rgba(255,255,255,.22) inset,0 24px 52px -34px rgba(0,0,0,.95)}
.home .card:hover{background:linear-gradient(180deg,rgba(255,255,255,.16),rgba(255,51,71,.11))}
.pill,.btn-ghost{
  border-color:rgba(255,255,255,.24);
  background:linear-gradient(180deg,rgba(255,255,255,.10),rgba(255,51,71,.055));
  -webkit-backdrop-filter:blur(18px) saturate(170%);backdrop-filter:blur(18px) saturate(170%);
  box-shadow:0 1px 0 rgba(255,255,255,.24) inset,0 20px 44px -32px rgba(0,0,0,.9)}
.opt{transition:background .3s var(--ease),border-radius .3s var(--ease)}

/* continuous decorative animations are paused while the page is scrolling so
   they stop competing with scroll painting, then resume when it settles */
body.is-scrolling .aura span,
body.is-scrolling .shapes i,
body.is-scrolling .marquee-track,
body.is-scrolling .credits-big::before,
body.is-scrolling .sparkles i,
body.is-scrolling .cb-dust i,
body.is-scrolling .ig-ic{animation-play-state:paused}

/* the footer card runs a dozen small animations; they only tick while the card
   is on screen and the page is idle, so they never compete with scrolling */
.credits-big,.credits-big *,.credits-big::before,.credits-big::after{animation-play-state:paused}
.credits-big.live,.credits-big.live *,.credits-big.live::before,.credits-big.live::after{animation-play-state:running}
body.is-scrolling .credits-big,body.is-scrolling .credits-big *,
body.is-scrolling .credits-big::before,body.is-scrolling .credits-big::after{animation-play-state:paused}
.q-body .opt:hover:not(.done){background:rgba(255,255,255,.06)}

/* ---------- numeric text input ---------- */
.num-input{display:block;width:100%;max-width:380px;margin:10px auto 0;padding:9px 12px;border:1px solid rgba(255,255,255,.15);border-radius:8px;background:rgba(255,255,255,.04);color:#e8e8ee;font-size:15px;font-family:inherit;outline:none;transition:border-color .2s,background .2s}
.num-input:focus{border-color:rgba(255,51,71,.6);background:rgba(255,255,255,.07)}
.num-input.is-correct{background:rgba(34,197,94,.12);border-color:rgba(34,197,94,.45);color:#dcfce7}
.num-input.is-wrong{background:rgba(224,27,46,.12);border-color:rgba(224,27,46,.45);color:#ffd9dd}
.num-input::placeholder{color:#6b6b78}
.num-hint{font-size:12px;color:#6b6b78;text-align:center;margin-top:6px;min-height:16px}
.num-hint.ok{color:#4ade80}
.num-hint.bad{color:#ff6b7a}

/* reveal-answer button */
.q-reveal{margin:14px 0 0;padding:7px 15px;border-radius:999px;font:inherit;
  font-size:12.5px;color:#ffb3bb;background:rgba(224,27,46,.12);
  border:1px solid rgba(255,51,71,.32);cursor:pointer;
  transition:background .3s var(--ease),color .3s var(--ease),border-color .3s var(--ease)}
.q-reveal:hover{background:rgba(224,27,46,.22);color:#fff}
.q-reveal:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:2px}
.q-reveal.done{cursor:default;color:#dcfce7;background:rgba(34,197,94,.14);
  border-color:rgba(34,197,94,.45)}
.q-reveal[disabled]{cursor:default;opacity:.62}
.q-reveal.done[disabled]{opacity:.92}

/* question text size: three steps set by the floating A- / A+ pill */
body.ts-1 .q-title{font-size:19px}
body.ts-1 .q-body{font-size:17.5px}
body.ts-1 .opt-k{width:24px;height:24px;font-size:12px}
body.ts-1 .fixed-table,body.ts-1 .tf-table{font-size:15px}
body.ts-1 .abac-table td{font-size:15px}
body.ts-1 .num-input{font-size:16.5px}
body.ts-1 .q-reveal{font-size:13.5px;padding:9px 17px}
body.ts-1 .key-body{font-size:15px}
body.ts-2 .q-title{font-size:21px}
body.ts-2 .q-body{font-size:19.5px}
body.ts-2 .opt-k{width:27px;height:27px;font-size:13px}
body.ts-2 .fixed-table,body.ts-2 .tf-table{font-size:16.5px}
body.ts-2 .abac-table td{font-size:16.5px}
body.ts-2 .num-input{font-size:18px}
body.ts-2 .q-reveal{font-size:14.5px;padding:10px 19px}
body.ts-2 .key-body{font-size:16.5px}

/* ---------- option picking ---------- */
.q.pick .opt{cursor:pointer;border-radius:12px;padding:9px 10px;margin:2px -6px;
  border-top-color:rgba(255,255,255,.06);touch-action:manipulation;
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
.shapes i:nth-child(2){width:300px;height:300px;right:-90px;top:24%;
  background:radial-gradient(circle,rgba(224,27,46,.15),transparent 68%);
  animation-delay:-9s}
.shapes i:nth-child(3){width:130px;height:130px;left:11%;bottom:15%;border-radius:26px;
  border:1px solid rgba(255,255,255,.055);animation:shapeSpin 64s linear infinite}
.shapes i:nth-child(4){width:7px;height:7px;left:27%;top:36%;
  background:rgba(255,51,71,.55);box-shadow:0 0 18px 4px rgba(255,51,71,.25);
  animation-delay:-14s}
.shapes i:nth-child(5){width:200px;height:200px;right:14%;bottom:6%;
  background:radial-gradient(circle,rgba(96,124,255,.10),transparent 70%);
  animation-delay:-20s}
.shapes i:nth-child(6){width:76px;height:76px;left:50%;top:10%;
  border:1px dashed rgba(255,255,255,.08);
  animation:shapeSpin 96s linear infinite reverse}
@keyframes shapeDrift{from{transform:translate3d(0,0,0)}
  to{transform:translate3d(26px,-34px,0) scale(1.06)}}
@keyframes shapeSpin{from{transform:rotate(0)}to{transform:rotate(360deg)}}

/* ---------- home reveal ---------- */
@keyframes riseIn{from{opacity:0;transform:translateY(26px) scale(.985);filter:blur(8px)}
  to{opacity:1;transform:none;filter:blur(0)}}
.home.enter .hero-main > *,
.home.enter .hero-side > *,
.home.enter .chapters-head,
.home.enter .marquee,
.home.enter footer.site{animation:riseIn .85s var(--ease) backwards}
.home.enter .hero-main > *:nth-child(1){animation-delay:.02s}
.home.enter .hero-main > *:nth-child(2){animation-delay:.09s}
.home.enter .hero-main > *:nth-child(3){animation-delay:.16s}
.home.enter .hero-main > *:nth-child(4){animation-delay:.23s}
.home.enter .hero-side > *:nth-child(1){animation-delay:.14s}
.home.enter .hero-side > *:nth-child(2){animation-delay:.2s}
.home.enter .hero-side > *:nth-child(3){animation-delay:.26s}
.home.enter .chapters-head{animation-delay:.12s}
.home.enter .marquee{animation-delay:.18s}
.home.enter footer.site{animation-delay:.1s}
.home.enter .card{animation:cardIn .75s var(--ease) backwards;
  animation-delay:calc(var(--i,0) * 38ms + 120ms)}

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
/* tablet: one hero column; the side cards sit in a two-column strip under it */
@media (max-width:960px){
  .wrap{padding:0 22px}
  .hero{grid-template-columns:1fr;row-gap:20px;align-items:start;padding:26px 0 18px}
  .hero-side{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
  .hero-side .cont{grid-column:1 / -1}
  .hero-side .cont .go{display:inline-flex}
  .grid{grid-template-columns:repeat(auto-fill,minmax(222px,1fr));gap:13px}
  .hud{gap:10px}
  .stat + .stat{padding-left:10px}
  .stat b{font-size:20px}
  .stat span{font-size:8.5px;letter-spacing:.14em}
  .pill{padding:6px 11px;font-size:9.5px;letter-spacing:.14em}
  .bar-in{padding:13px 22px}
  .toolpage{padding:30px 22px 80px}
}
@media (max-width:640px){
  .wrap{padding:0 16px}
  .hero{padding:22px 0 14px;row-gap:18px}
  .hero-main{gap:10px}
  .hero h1{font-size:clamp(34px,9.8vw,44px)}
  .hero-side{grid-template-columns:minmax(0,1fr);gap:12px}
  .topbar{padding:14px 0 0}
  .topbar-in{flex-direction:column;align-items:flex-start;gap:10px}
  .brand{font-size:11px;letter-spacing:.2em}
  .brand-sub,.brand-txt{display:none}
  .brand-name{font-size:17px}
  .hud{width:100%;justify-content:space-between;gap:8px;flex-wrap:nowrap}
  .stat{gap:5px}
  .stat + .stat{padding-left:10px}
  .stat b{font-size:17px}
  .stat span{font-size:8px;letter-spacing:.1em}
  .pill{display:none}
  .grid{grid-template-columns:1fr;gap:10px}
  /* phone chapter list: compact two-line rows instead of tall cards */
  .card{display:grid;grid-template-columns:auto minmax(0,1fr) auto;
    grid-template-areas:"top title title" "prog prog arrow";
    align-items:center;column-gap:10px;row-gap:7px;
    padding:13px 15px 12px;min-height:0;border-radius:18px}
  .card::after,.card .shade{border-radius:18px}
  .card .wm{display:none}
  .card .top{grid-area:top;flex:none;gap:8px}
  .card .top .no{height:22px;padding:0 8px;font-size:9.5px}
  .card .qn{font-size:9.5px;letter-spacing:.1em}
  .card h3{grid-area:title;min-width:0;font-size:15px;line-height:1.3}
  .card .card-prog{grid-area:prog;margin:0;font-size:9px;letter-spacing:.08em;gap:6px}
  .card .card-prog .ring{width:16px;height:16px}
  .card .arrow{grid-area:arrow;margin:0;justify-self:end;font-size:9px;letter-spacing:.08em;gap:6px}
  .card .arrow svg{width:11px;height:11px}
  .home .card{-webkit-backdrop-filter:none;backdrop-filter:none}
  .chapters{padding:22px 0 40px}
  .chapters-head,.tools-head{padding-top:20px;margin-bottom:18px}
  .chapters-head .count,.tools-head .count{font-size:11px}
  .tools{padding:0 0 34px}
  .tool{padding:20px 20px 18px;min-height:124px}
  .cont a{padding:14px 16px;gap:12px;border-radius:20px}
  .cont-ic{width:36px;height:36px;border-radius:12px}
  .hero-side .cont .go{display:none}
  .cont-txt{font-size:13px}
  .cont-bar{max-width:none}
  .goal{padding:14px 16px;border-radius:20px}
  .side-pdf{padding:14px 16px;border-radius:20px}
  .marquee{margin:4px -16px 0}
  .foot-row{justify-content:center;text-align:center;font-size:10px;gap:8px}
  .minibar-in{padding:10px 16px}
  .minibar-brand{letter-spacing:.14em;font-size:10px}
  .minibar-stat{font-size:9.5px;gap:6px}
  .bar-in{padding:12px 16px}
  .toolpage{padding:24px 16px 70px}
  .mk-setup{padding:16px;gap:12px}
  .mk-result{padding:18px}
  .q-body{padding-left:0}
  .q-meta{padding-left:0}
  .opt{padding:8px 0}
  .chapter{padding:22px 16px 70px}
  .chapter header{padding:20px;border-radius:20px}
  .q{padding:20px 16px;border-radius:18px}
  .q.pick .opt{padding:12px 10px;min-height:46px}
  .opt{padding:10px 0}
  .opt-k{width:26px;height:26px;font-size:12px;margin-top:0}
  .q-flag{width:40px;height:40px}
  .q-flag svg{width:17px;height:17px}
  .q-reveal{padding:11px 18px;min-height:44px;font-size:13px}
  .kchip{padding:11px 12px;min-height:44px}
  .back{padding:6px 0}
  .btn-red,.btn-ghost2{min-height:44px}
  .mk-setup select{min-height:44px}
  .mk-opts label{font-size:13px}
  .mk-opts input{width:20px;height:20px}
  .mk-rev{padding:14px}
  .mk-rv-item{padding:11px 12px}
  .txt-ctl{right:16px;bottom:82px}
  figure.fig{max-width:100%!important;padding:7px;border-radius:14px}
  .table-scroll>table.fixed-table{min-width:440px}
  .table-scroll>table.sheet-table{min-width:0;width:100%}
}

/* ---------- print ---------- */
@media print{
  @page{margin:14mm}
  html,body{background:#fff!important;color:#111!important}
  .shapes,.progress,.totop,.marquee,.bar,.aura,.grain,.q-toast,.minibar,.txt-ctl,
  footer.site,.chapters-head,.home::before,.home::after{display:none!important}
  .wrap{max-width:100%;padding:0}
  .chapter{padding:0;max-width:100%}
  .chapter header,.q,.key,.fixed-table th{background:#fff!important;color:#111!important;
    border-color:#bbb!important;box-shadow:none!important;
    backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
  .chapter h1,.q-title,.q-body p,.opt-v,.numitem,.kchip,.kchip i,.key-txt,
  .fixed-table,.tf-table,.abac-table td{color:#111!important}
  .chapter .no,.q-no,.kchip b{color:#b00018!important}
  .q{break-inside:avoid;page-break-inside:avoid;margin-bottom:10px}
  .q:hover{transform:none;box-shadow:none}
  .q::before{display:none}
  .q-body,.q-meta{padding-left:0}
  .q-meta,.key-txt i,.key-note{color:#555!important}
  .opt{background:none!important}
  .table-scroll{overflow:visible!important}
  .table-scroll>table.fixed-table{min-width:0!important}
  figure.fig{page-break-inside:avoid;border-color:#bbb}
  .key{border-color:#bbb!important}
  .key-body,.key-grid{background:none!important}
  .key::after{display:none}
}

/* ---------- study tools ---------- */
.tools{padding:0 0 44px}
.tools-head{display:flex;align-items:center;justify-content:space-between;gap:16px;
  border-top:1px solid rgba(255,110,125,.24);padding-top:24px;margin-bottom:22px;flex-wrap:wrap}
.tools-head h2{margin:0;display:inline-flex;align-items:center;gap:10px;font-size:12px;
  letter-spacing:.22em;text-transform:uppercase;color:#ffd0d5;font-weight:600}
.tools-head .count{font-size:11.5px;letter-spacing:.04em;color:#b9b9c2}
.tools-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.tool{position:relative;overflow:hidden;display:flex;flex-direction:column;gap:8px;
  padding:24px 26px 22px;min-height:136px;border-radius:22px;
  border:1px solid rgba(255,255,255,.2);
  background:linear-gradient(180deg,rgba(255,255,255,.10),rgba(255,51,71,.07));
  -webkit-backdrop-filter:blur(12px) saturate(150%);backdrop-filter:blur(12px) saturate(150%);
  box-shadow:0 1px 0 rgba(255,255,255,.22) inset,0 18px 44px -34px #000;
  transition:border-color .3s var(--ease),transform .3s var(--ease)}
.tool::before{content:"";position:absolute;left:0;right:0;top:0;height:2px;pointer-events:none;
  background:linear-gradient(90deg,transparent,#ff3347 28%,#ff8e9a 50%,#ff3347 72%,transparent);
  transform:scaleX(0);transition:transform .45s var(--ease)}
.tool:hover{border-color:rgba(255,51,71,.5);transform:translateY(-3px)}
.tool:hover::before{transform:scaleX(1)}
.tool-no{font-size:10.5px;font-weight:700;letter-spacing:.12em;color:#ff8e9a;
  font-variant-numeric:tabular-nums}
.tool b{font-size:17px;color:#fff;font-weight:600;letter-spacing:-.015em}
.tool .tdesc{font-size:12.5px;color:#d0d0d9;line-height:1.55;max-width:300px}
.tool-arrow{margin-top:auto;align-self:flex-end;display:grid;place-items:center;width:28px;height:28px;
  border-radius:50%;border:1px solid rgba(255,255,255,.16);color:#dcdce3;
  transition:transform .35s var(--ease),border-color .35s var(--ease),color .35s var(--ease)}
.tool-arrow svg{width:12px;height:12px}
.tool:hover .tool-arrow{transform:translateX(3px);border-color:rgba(255,51,71,.55);color:#fff}

/* continue card: last chapter + a small red progress line */
.cont{display:none;margin:0 0 14px}
.cont.on{display:block}
.cont a{position:relative;display:flex;align-items:center;gap:16px;padding:18px 22px;border-radius:22px;
  border:1px solid rgba(255,110,125,.3);
  background:linear-gradient(120deg,rgba(224,27,46,.16),rgba(255,255,255,.05) 58%);
  box-shadow:0 1px 0 rgba(255,255,255,.14) inset,0 22px 46px -34px rgba(0,0,0,.9);
  transition:transform .35s var(--ease),border-color .35s var(--ease),background .35s var(--ease)}
.cont a:hover{transform:translateY(-2px);border-color:rgba(255,51,71,.55);
  background:linear-gradient(120deg,rgba(224,27,46,.22),rgba(255,255,255,.07) 58%)}
.cont-ic{flex:none;width:42px;height:42px;border-radius:14px;display:grid;place-items:center;
  color:#fff;background:linear-gradient(180deg,#ff3347,#c8121f);
  box-shadow:0 10px 24px -12px rgba(224,27,46,.9)}
.cont-ic svg{width:15px;height:15px}
.cont-body{display:flex;flex-direction:column;gap:4px;min-width:0;flex:1}
.cont-k{font-size:9.5px;letter-spacing:.2em;text-transform:uppercase;color:#f0a7ad;font-weight:600}
.cont-txt{font-size:13.5px;color:#e4e4ea;line-height:1.4;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
.cont b{color:#fff;font-weight:600}
.cont-txt em{font-style:normal;color:#b9b9c2}
.cont-txt b + em::before{content:" · "}
.cont-bar{display:block;height:4px;max-width:340px;margin-top:2px;border-radius:99px;
  background:rgba(255,255,255,.1);overflow:hidden}
.cont-bar i{display:block;height:100%;width:calc(var(--p,0) * 1%);border-radius:99px;
  background:linear-gradient(90deg,#ff3347,#ff8e9a);transition:width .5s var(--ease)}
.cont .go{margin-left:auto;flex:none;padding:8px 14px;border-radius:999px;
  border:1px solid rgba(255,51,71,.45);background:rgba(224,27,46,.18);
  font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:#fff;
  transition:background .3s var(--ease),border-color .3s var(--ease)}
.cont a:hover .go{background:rgba(224,27,46,.3);border-color:rgba(255,51,71,.7)}

.card-prog{margin-top:2px;display:flex;align-items:center;gap:8px;font-size:10px;
  letter-spacing:.1em;text-transform:uppercase;color:#cdcdd6}
.card-prog .ring{width:20px;height:20px;border-radius:50%;flex:none;
  background:conic-gradient(var(--red-2) calc(var(--p,0) * 1%),rgba(255,255,255,.15) 0);
  -webkit-mask:radial-gradient(farthest-side,transparent 60%,#000 61%);
  mask:radial-gradient(farthest-side,transparent 60%,#000 61%)}
.card-prog.full{color:#7bf1a3}

.tool-top{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:20px}
.q.mkq .opt{cursor:pointer}
.q.mkq .opt:hover{background:rgba(255,255,255,.045)}
.q.mkq .opt.sel{border-color:rgba(255,51,71,.62);background:rgba(255,51,71,.15)}
.q.mkq .opt.sel .opt-k{border-color:rgba(255,51,71,.8);color:#ffb3bb}

/* ---------- mock / drill / progress ---------- */
.toolpage{padding:36px 24px 90px;max-width:var(--max);margin:0 auto}
.toolpage h1{margin:0 0 6px;font-size:clamp(26px,4vw,38px);letter-spacing:-.025em;color:#fff}
.toolpage .sub{color:#8a8a93;font-size:14px;margin:0 0 20px}
.mk-setup{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;
  padding:20px;border-radius:18px;border:1px solid rgba(255,255,255,.12);
  background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.018))}
.mk-setup label{display:flex;flex-direction:column;gap:7px;font-size:10.5px;
  letter-spacing:.14em;text-transform:uppercase;color:#8a8a93}
.mk-setup select{width:100%;font:inherit;font-size:14px;color:#e8e8ee;border-radius:10px;
  padding:10px 12px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.045);
  outline:none;cursor:pointer}
.mk-setup select option{background:#151517;color:#e8e8ee}
.mk-actions{display:flex;gap:12px;align-items:center;margin-top:16px;flex-wrap:wrap}
.btn-red{font:inherit;font-size:13px;font-weight:600;color:#fff;padding:11px 22px;border-radius:999px;
  cursor:pointer;border:1px solid rgba(255,51,71,.55);
  background:linear-gradient(180deg,#ff3347,#c8121f);box-shadow:0 12px 30px -16px rgba(224,27,46,.9)}
.btn-red:hover{filter:brightness(1.07)}
.btn-ghost2{font:inherit;font-size:13px;color:#dcdce3;padding:10px 18px;border-radius:999px;
  cursor:pointer;border:1px solid rgba(255,255,255,.18);background:rgba(255,255,255,.04)}
.btn-ghost2:hover{border-color:rgba(255,51,71,.5);color:#fff}
.mk-bar{position:sticky;top:0;z-index:22;display:flex;justify-content:space-between;align-items:center;
  gap:12px;padding:12px 0;margin-bottom:10px;font-size:13px;color:#dcdce3;
  background:rgba(8,8,10,.94);border-bottom:1px solid rgba(255,255,255,.08)}
.mk-bar b{font-variant-numeric:tabular-nums}
.mk-bar .warn{color:#ff8e9a}
.mk-q.answered{box-shadow:0 0 0 1px rgba(34,197,94,.28) inset}
.mk-result{padding:22px;border-radius:18px;border:1px solid rgba(255,255,255,.12);
  background:linear-gradient(180deg,rgba(255,255,255,.06),rgba(255,255,255,.02));margin-bottom:18px}
.mk-score{font-size:44px;font-weight:700;color:#fff;line-height:1.1}
.mk-score span{font-size:16px;color:#8a8a93;font-weight:400}
.mk-sub{color:#8a8a93;font-size:13px;margin:6px 0 0}
.mk-table{width:100%;border-collapse:collapse;font-size:13px;margin-top:14px}
.mk-table th,.mk-table td{text-align:left;padding:7px 8px;border-bottom:1px solid rgba(255,255,255,.08)}
.mk-table th{font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:#8a8a93;font-weight:500}
.mk-table td:last-child,.mk-table th:last-child{text-align:right}
.missed{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.missed a{padding:6px 10px;border-radius:9px;font-size:12px;color:#ffb3bb;
  border:1px solid rgba(255,51,71,.32);background:rgba(224,27,46,.1)}
.missed a:hover{color:#fff;background:rgba(224,27,46,.2)}
.mk-opts{display:flex;flex-wrap:wrap;gap:10px 18px;margin-top:14px}
.mk-opts label{display:inline-flex;align-items:center;gap:8px;font-size:12px;color:#d0d0d9;cursor:pointer}
.mk-opts input{width:16px;height:16px;margin:0;accent-color:#ff3347;cursor:pointer}
.mk-msg{margin:12px 0 0;color:#ff8e9a;font-size:12.5px}
.mk-rev{padding:18px 20px;border-radius:18px;border:1px solid rgba(255,255,255,.12);
  background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.018));margin-bottom:18px}
.mk-rev>summary{display:flex;align-items:center;gap:10px;cursor:pointer;list-style:none;
  font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#ffd0d5;font-weight:600}
.mk-rev>summary::-webkit-details-marker{display:none}
.mk-rev>summary::after{content:"\25be";margin-left:auto;color:#9a9aa2;transition:transform .3s var(--ease)}
.mk-rev[open]>summary::after{transform:rotate(180deg)}
.mk-rev>summary span{font-size:10.5px;letter-spacing:.08em;color:#8a8a93;font-weight:500}
.mk-rv-list{list-style:none;margin:14px 0 0;padding:0;display:flex;flex-direction:column;gap:10px}
.mk-rv-item{padding:12px 14px;border-radius:14px;border:1px solid rgba(255,255,255,.1);
  background:rgba(255,255,255,.025)}
.mk-rv-item.ok{border-color:rgba(34,197,94,.28)}
.mk-rv-item.bad{border-color:rgba(255,51,71,.3)}
.mk-rv-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.mk-rv-n{display:inline-flex;align-items:center;justify-content:center;min-width:30px;height:21px;padding:0 7px;
  border-radius:999px;font-size:10px;font-weight:700;color:#fff;background:rgba(255,255,255,.1);
  font-variant-numeric:tabular-nums}
.mk-rv-item.ok .mk-rv-n{background:rgba(34,197,94,.2);color:#7bf1a3}
.mk-rv-item.bad .mk-rv-n{background:rgba(224,27,46,.22);color:#ff9aa5}
.mk-rv-ref{font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:#9a9aa2}
.mk-rv-tag{margin-left:auto;font-size:10px;letter-spacing:.12em;text-transform:uppercase;font-weight:600;color:#9a9aa2}
.mk-rv-item.ok .mk-rv-tag{color:#7bf1a3}
.mk-rv-item.bad .mk-rv-tag{color:#ff8e9a}
.mk-rv-q{margin:0 0 8px;font-size:13.5px;line-height:1.5;color:#e4e4ea;overflow-wrap:anywhere}
.mk-rv-ans{display:flex;flex-direction:column;gap:4px;font-size:12.5px;line-height:1.5;color:#b9b9c2}
.mk-rv-ans b{color:#fff;font-weight:600}
.mk-rv-yours.bad b{color:#ff9aa5}
.mk-rv-yours.good b{color:#7bf1a3}
.mk-rv-correct b{color:#7bf1a3}
.mk-rv-link{align-self:flex-start;margin-top:4px;font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;
  color:#ffb3bb;border-bottom:1px solid rgba(255,51,71,.35);padding-bottom:1px}
.mk-rv-link:hover{color:#fff;border-color:#ff3347}
.mk-qs.paused{filter:blur(7px);opacity:.5;pointer-events:none;user-select:none}
.mk-bar .mk-pause{margin-left:auto}
.mk-pause.on{border-color:rgba(255,51,71,.55);color:#fff}

/* ---------- bookmarks + daily goal ---------- */
.q-flag{margin-left:auto;flex:none;align-self:center;display:inline-flex;align-items:center;justify-content:center;
  width:32px;height:32px;padding:0;border-radius:9px;cursor:pointer;
  border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.03);color:#8a8a93;
  transition:color .2s,background .2s,border-color .2s}
.q-flag svg{width:15px;height:15px}
.q-flag:hover{color:#fff;border-color:rgba(255,51,71,.5);background:rgba(224,27,46,.12)}
.q-flag:focus-visible{outline:2px solid rgba(255,51,71,.7);outline-offset:2px}
.q-flag.on{color:#ffb3bb;border-color:rgba(255,51,71,.5);background:rgba(224,27,46,.16)}
.q-flag.on svg{fill:currentColor}
.goal{margin:0 0 24px;padding:16px 20px;border-radius:22px;border:1px solid rgba(255,110,125,.22);
  background:linear-gradient(180deg,rgba(255,255,255,.07),rgba(255,51,71,.045));
  box-shadow:0 1px 0 rgba(255,255,255,.1) inset}
.goal-top{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.goal-top b{font-size:10px;letter-spacing:.2em;text-transform:uppercase;color:#ff8e9a;font-weight:600}
.goal-top span{font-size:13px;color:#e4e4ea}
.goal .pbar{margin-top:12px}
.goal.done{border-color:rgba(34,197,94,.35)}
.goal.done .goal-top b{color:#7bf1a3}
.goal-done{margin-top:8px;font-size:12px;color:#7bf1a3}

/* PDF link card in the hero side column */
.side-pdf{position:relative;display:flex;align-items:center;gap:14px;padding:16px 18px;border-radius:22px;
  border:1px solid rgba(255,255,255,.2);
  background:linear-gradient(180deg,rgba(255,255,255,.10),rgba(255,51,71,.07));
  -webkit-backdrop-filter:blur(12px) saturate(150%);backdrop-filter:blur(12px) saturate(150%);
  box-shadow:0 1px 0 rgba(255,255,255,.22) inset,0 18px 44px -34px #000;
  transition:transform .3s var(--ease),border-color .3s var(--ease)}
.side-pdf:hover{transform:translateY(-2px);border-color:rgba(255,51,71,.5)}
.sp-ic{flex:none;width:40px;height:40px;border-radius:13px;display:grid;place-items:center;
  color:#ffb3bb;border:1px solid rgba(255,110,125,.3);background:rgba(224,27,46,.12)}
.sp-ic svg{width:17px;height:17px}
.sp-body{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1}
.sp-k{font-size:9px;letter-spacing:.2em;text-transform:uppercase;color:#f0a7ad;font-weight:600}
.sp-body b{font-size:14.5px;color:#fff;font-weight:600;letter-spacing:-.01em;line-height:1.3}
.sp-desc{font-size:11.5px;color:#c4c4cd;line-height:1.4}
.sp-go{flex:none;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;
  border:1px solid rgba(255,255,255,.16);color:#dcdce3;
  transition:transform .3s var(--ease),border-color .3s var(--ease),color .3s var(--ease)}
.sp-go svg{width:12px;height:12px}
.side-pdf:hover .sp-go{transform:translateX(3px);border-color:rgba(255,51,71,.55);color:#fff}

/* ---------- progress ---------- */
.stat-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin-bottom:18px}
.stat-box{padding:16px;border-radius:16px;border:1px solid rgba(255,255,255,.12);
  background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.018))}
.stat-box b{display:block;font-size:26px;color:#fff;line-height:1.2}
.stat-box span{font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:#8a8a93}
/* the summary card at the top of My progress */
.pm-hero{position:relative;display:flex;align-items:center;gap:26px;flex-wrap:wrap;
  padding:24px 26px;margin-bottom:18px;border-radius:22px;overflow:hidden;
  border:1px solid rgba(255,51,71,.28);
  background:radial-gradient(120% 130% at 100% 0%,rgba(255,51,71,.2),rgba(255,51,71,0) 58%),
    linear-gradient(158deg,rgba(255,255,255,.08),rgba(255,255,255,.015))}
.pm-ring{position:relative;width:142px;height:142px;border-radius:50%;flex:none;
  background:conic-gradient(from -90deg,#ff3347 calc(var(--p,0) * 1%),rgba(255,255,255,.1) 0)}
.pm-ring::before{content:"";position:absolute;inset:13px;border-radius:50%;background:#0d0d11}
.pm-ring div{position:absolute;inset:0;display:flex;flex-direction:column;
  align-items:center;justify-content:center;text-align:center;padding-top:2px}
.pm-ring b{display:block;font-size:30px;font-weight:700;color:#fff;line-height:1;font-variant-numeric:tabular-nums}
.pm-ring span{display:block;margin-top:5px;font-size:9px;letter-spacing:.16em;text-transform:uppercase;color:#8a8a93}
.pm-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));gap:10px;flex:1;min-width:220px}
.pm-kpi{padding:14px 16px;border-radius:14px;border:1px solid rgba(255,255,255,.1);
  background:linear-gradient(180deg,rgba(255,255,255,.07),rgba(255,255,255,.02))}
.pm-kpi b{display:block;font-size:22px;font-weight:700;color:#fff;line-height:1.2;font-variant-numeric:tabular-nums}
.pm-kpi span{display:block;margin-top:4px;font-size:9px;letter-spacing:.13em;text-transform:uppercase;color:#8a8a93}
.pbar{height:6px;border-radius:99px;background:rgba(255,255,255,.1);overflow:hidden}
.pbar i{display:block;height:100%;background:linear-gradient(90deg,#ff3347,#ff8e9a)}

/* ---------- explanations ---------- */
.q-why{margin:14px 0 0;padding:12px 15px;border-radius:0 12px 12px 0;
  border-left:2px solid rgba(255,51,71,.55);background:rgba(255,255,255,.035);
  font-size:13px;line-height:1.62;color:#b9b9c2;animation:keyIn .4s var(--ease)}
.q-why b{color:#fff;font-weight:600}
.q-why a{color:#ffb3bb;text-decoration:underline;text-underline-offset:3px}

/* phone tap targets + mock review sizing: last in the sheet so they win over
   the base question and practice-test rules above */
@media (max-width:640px){
  .bar-in .back{padding:12px 0}
  .q-flag{width:40px;height:40px}
  .q-flag svg{width:17px;height:17px}
  .btn-red,.btn-ghost2{min-height:44px}
  .mk-setup select{min-height:44px}
  .mk-opts{gap:12px 16px}
  .mk-opts label{font-size:13px;min-height:44px}
  .mk-opts input{width:20px;height:20px}
  .mk-msg{font-size:13px}
  .mk-rev{padding:14px}
  .mk-rv-item{padding:11px 12px}
  .mk-rv-q{font-size:14px}
  .mk-rv-ans{font-size:13px}
  .mk-rv-link{font-size:11px;padding:6px 0}
  .bar-right{gap:8px}
  .bar .meta{display:none}
  .ts-dec,.ts-inc{min-width:38px;height:38px;font-size:13px}
}

'''

JS = r'''
const data = JSON.parse(document.getElementById('site-data').textContent);
const chapters = data.chapters;
let imgs = data.imgs || {};
const IMAGES_URL = 'questions-images.json';
const IMG_PLACEHOLDER = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
let imgsReady = Object.keys(imgs).length > 0;
let imgsRequest = null;

/* gives one figure its picture, or holds the box in a quiet loading state
   until the diagram file arrives */
function showImage(el){
  const k = el.getAttribute('data-src');
  if (!k) return;
  const box = el.closest('figure') || el;
  if (imgs[k]){
    el.addEventListener('load', function(){ box.classList.remove('is-loading'); }, {once:true});
    el.src = imgs[k];
    el.removeAttribute('data-src');
  } else {
    box.classList.add('is-loading');
    el.src = IMG_PLACEHOLDER;
  }
}

/* the diagrams are about a megabyte of data, so they live in their own file:
   it is only requested when a chapter that really contains a figure is opened.
   The standalone single-file copy still carries them inline, and in that case
   imgsReady is already true and nothing is fetched. */
function chapterHasImages(ch){
  for (let i = 0; i < ch.items.length; i++){
    if ((ch.items[i].body || '').indexOf('data-src=') !== -1) return true;
  }
  return false;
}
function loadImages(){
  if (imgsReady) return Promise.resolve(imgs);
  if (imgsRequest) return imgsRequest;
  imgsRequest = fetch(IMAGES_URL, {credentials:'same-origin'})
    .then(function(r){
      if (!r.ok) throw new Error('image data http ' + r.status);
      return r.json();
    })
    .then(function(d){
      imgs = (d && d.imgs) || d || {};
      imgsReady = true;
      document.querySelectorAll('img[data-src]').forEach(showImage);
      return imgs;
    })
    .catch(function(err){
      imgsRequest = null;   /* allow a retry the next time such a chapter opens */
      document.querySelectorAll('.is-loading').forEach(function(b){ b.classList.remove('is-loading'); });
      throw err;
    });
  return imgsRequest;
}

function answerKey(ch){
  const rows = ch.items.map(q=>{
    const a = q.ans || '';
    return `<a class="kchip${a?'':' kdash'}" href="#ch${ch.n}" data-q="${q.num}" title="Go to question ${q.num}"><b>${q.num}</b><i>${a || '–'}</i></a>`;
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
          A dash means that question's answer is highlighted inside its own table.
          Click any answer to jump to its question.</p>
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
      <div class="bar-right">
        <span class="meta">Chapter ${ch.n} of ${chapters.length}</span>
        <span class="txt-ctl" role="group" aria-label="Question text size">
          <button class="ts-dec" type="button" aria-label="Smaller question text" title="Smaller question text" disabled>A−</button>
          <button class="ts-inc" type="button" aria-label="Larger question text" title="Larger question text">A+</button>
        </span>
      </div>
    </div></div>
    <div class="chapter">
      <header>
        <div class="no">Chapter ${String(ch.n).padStart(2,'0')}</div>
        <h1>${ch.title}</h1>
        <p class="lede">${ch.items.length} question${ch.items.length===1?'':'s'}</p>
      </header>
                  ${ch.items.map((q,i)=>`
        <article class="q fade${q.title?'':' bare'}${q.pick?' pick':''}"
          data-ch="${ch.n}" data-num="${q.num}" data-ans="${q.ans||''}">
          <div class="q-head"><span class="q-no">${q.num}</span>
            ${q.title?`<h2 class="q-title">${q.title}</h2>`:''}
            <button class="q-flag" type="button" aria-pressed="false" aria-label="Bookmark this question" title="Bookmark this question"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 3h12v18l-6-4-6 4z"/></svg></button></div>
          <div class="q-body">${q.body}</div>
          <div class="q-meta">PDF page ${q.page}</div>
        </article>`).join('')}
      ${answerKey(ch)}
    </div>`;
  return sec;
}

const root = document.getElementById('views');
const home = document.getElementById('home');
const builtChapters = new Map();

/* chapters are built the first time they are opened, so the home screen does
   not pay for 370 questions of DOM up front */
function setupChapter(sec){
  sec.querySelectorAll('img[data-src]').forEach(showImage);
  setupOptions(sec);
  setupNumeric(sec);
  observeAll(sec);
  restoreAnswers(sec);
  paintFlags(sec);
}

function chapterEl(n){
  const cached = builtChapters.get(n);
  if (cached) return cached;
  const ch = chapters.find(c=>c.n === n);
  if (!ch) return null;
  const sec = buildChapter(ch);
  root.appendChild(sec);
  builtChapters.set(n, sec);
  setupChapter(sec);
  if (!imgsReady && chapterHasImages(ch)) loadImages().catch(function(){});
  return sec;
}

/* ---------- option picking ---------- */
function toastFor(q){
  let t = q.querySelector('.q-toast');
  if (!t) {
    t = document.createElement('div');
    t.className = 'q-toast';
    t.setAttribute('role', 'status');
    t.innerHTML = '<span>Not quite... for more detailed explanation use the pdf on homepage</span>';
    q.appendChild(t);
  }
  clearTimeout(t._timer);
  requestAnimationFrame(()=>t.classList.add('show'));
  t._timer = setTimeout(()=>{ t.classList.remove('show'); }, 12000);
}
function pickOption(opt){
  const q = opt.closest('.q');
  if (!q || opt.classList.contains('done')) return;
  const ans = (q.getAttribute('data-ans') || '').split('');
  const k = opt.getAttribute('data-k') || '';
  const group = opt.classList.contains('opt-row') ? '.opt-row' : '.opt';
  opt.classList.add('done');
  if (opt.getAttribute('role') === 'button') opt.setAttribute('aria-pressed', 'true');
  if (ans.indexOf(k) !== -1) {
    opt.classList.add('is-correct');
    const got = q.querySelectorAll(group + '.is-correct').length;
    if (got >= new Set(ans).size) q.classList.add('solved');
  } else {
    opt.classList.add('is-wrong');
    toastFor(q);
    addReveal(q);
  }
}
function addReveal(q){
  if (q.querySelector('.q-reveal')) return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'q-reveal';
  btn.textContent = 'Reveal the answer';
  (q.querySelector('.q-body') || q).appendChild(btn);
}
function revealAnswer(q){
  const ans = (q.getAttribute('data-ans') || '').split('').filter(Boolean);
  if (!ans.length) return;
  const group = q.querySelector('.opt-row[data-k]') ? '.opt-row' : '.opt';
  q.querySelectorAll(group).forEach(o=>{
    if (ans.indexOf(o.getAttribute('data-k')) === -1) return;
    o.classList.add('is-correct', 'done');
    if (o.getAttribute('role') === 'button') o.setAttribute('aria-pressed', 'true');
  });
  /* the feedback text stays the same after revealing; only the button locks */
  const t = q.querySelector('.q-toast');
  if (t) {
    clearTimeout(t._timer);
    t._timer = setTimeout(()=>t.classList.remove('show'), 8000);
  }
  const btn = q.querySelector('.q-reveal');
  if (btn) {
    btn.classList.add('done');
    btn.disabled = true;
  }
}
document.addEventListener('click', e=>{
  const chip = e.target.closest && e.target.closest('.kchip');
  if (chip) {
    const qn = chip.getAttribute('data-q');
    const sec = chip.closest('.page');
    const target = sec && sec.querySelector('.q[data-num="' + qn + '"]');
    if (target) {
      /* the chip's own href is "#chN", which would send the browser back to the
         top of the chapter and cancel the scroll below: keep the hash as it is */
      if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) e.preventDefault();
      target.scrollIntoView({behavior:'smooth', block:'start'});
      target.classList.add('flash');
      clearTimeout(target._flash);
      target._flash = setTimeout(()=>target.classList.remove('flash'), 1900);
    }
    return;
  }
  const rv = e.target.closest && e.target.closest('.q-reveal');
  if (rv) {
    const q = rv.closest('.q');
    if (q) revealAnswer(q);
    return;
  }
  const opt = e.target.closest && e.target.closest('.q.pick .opt, .q.pick .opt-row');
  if (opt) pickOption(opt);
  // True/False cell click handler (checked against the answer key)
  const tfCell = e.target.closest && e.target.closest('.tf-cell');
  if (tfCell) {
    const table = tfCell.closest('.tf-table');
    if (!table) return;
    const row = tfCell.closest('tr');
    if (!row) return;
    const rows = Array.from(table.querySelectorAll('tr')).filter(r => r.querySelector('.tf-cell'));
    const key = (table.getAttribute('data-key') || '').toUpperCase();
    const expected = key[rows.indexOf(row)] || '';
    const picked = (tfCell.getAttribute('data-stmt') || '').charAt(0).toUpperCase();
    row.querySelectorAll('.tf-cell').forEach(c => c.classList.remove('tf-ok','tf-no'));
    if (!expected) return;
    tfCell.classList.add(picked === expected ? 'tf-ok' : 'tf-no');
  }
});
document.addEventListener('keydown', e=>{
  if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
  const opt = e.target.closest && e.target.closest('.q.pick .opt, .q.pick .opt-row');
  if (!opt) return;
  e.preventDefault();
  pickOption(opt);
});
function setupOptions(scope){
  scope.querySelectorAll('.q.pick .opt, .q.pick .opt-row').forEach(o=>{
    o.tabIndex = 0;
    o.setAttribute('role', 'button');
    o.setAttribute('aria-pressed', 'false');
  });
}

/* ---------- numeric text input ---------- */
function setupNumeric(scope){
scope.querySelectorAll('.q[data-ans]').forEach(q=>{
  const ans = q.getAttribute('data-ans') || '';
  // Only process numeric answers (not letter answers like A/B/C/D)
  if (!ans || /^[A-D]+$/.test(ans)) return;
  // Check if question already has option divs (it's a multiple choice question)
  if (q.querySelector('.opt[data-k]')) return;
  const body = q.querySelector('.q-body');
  if (!body) return;
  // Don't add if there's already a num-input
  if (body.querySelector('.num-input')) return;
  // Extract numeric value, handling answers with units like "1,265 units"
  const numVal = ans.replace(/[$,\s%]/g, '').replace(/[a-zA-Z]/g, '');
  const hint = document.createElement('div');
  hint.className = 'num-hint';
  hint.textContent = 'Type your answer and press Enter';
  const input = document.createElement('input');
  input.type = 'text';
  input.className = 'num-input';
  input.placeholder = 'Type your answer here (e.g. 58000 or $58,000)';
  input.setAttribute('autocomplete', 'off');
  input.setAttribute('spellcheck', 'false');
  input.addEventListener('keydown', e=>{
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const got = input.value.replace(/[$,\s%]/g, '').replace(/[a-zA-Z]/g, '');
    if (!got) return;
    if (got === numVal) {
      input.classList.add('is-correct');
      hint.textContent = '✓ Correct! Well done.';
      hint.className = 'num-hint ok';
    } else {
      input.classList.add('is-wrong');
      hint.textContent = '✗ Not quite — check the workings and try again.';
      hint.className = 'num-hint bad';
    }
  });
  body.appendChild(input);
  body.appendChild(hint);
});
}

const io = new IntersectionObserver(es=>{
  es.forEach(e=>{ if(e.isIntersecting){ e.target.classList.add('in'); io.unobserve(e.target);} });
},{rootMargin:'0px 0px -8% 0px'});
function observeAll(scope){
  (scope || document).querySelectorAll('.q.fade').forEach(el=>io.observe(el));
}

function show(){
  const h = location.hash.replace('#','');
  const m = /^ch(\d+)(?:q(\d+))?$/.exec(h);
  const tool = (h === 'mock' || h === 'progress') ? h : null;
  const page = m ? chapterEl(Number(m[1])) : (tool ? toolEl(tool) : null);
  if (m) applyTextSize(getTextSize());
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  if (page) {
    home.style.display='none';
    page.classList.add('active');
    document.body.classList.remove('paging');
    void document.body.offsetWidth;
    document.body.classList.add('paging');
    window.scrollTo(0,0);
    page.querySelectorAll('.fade').forEach(el=>el.classList.add('in'));
    if (m && m[2]) {
      const t = page.querySelector('.q[data-num="' + m[2] + '"]');
      if (t) setTimeout(function(){ t.scrollIntoView({block:'start'}); t.classList.add('flash'); }, 90);
    }
    if (tool === 'mock') mockEnter(page);
    if (tool === 'progress') progressEnter(page);
  } else {
    home.style.display='block';
    home.classList.remove('enter');
    void home.offsetWidth;
    home.classList.add('enter');
    window.scrollTo(0,0);
    paintHome();
  }
}
/* Google Analytics 4 (G-G2G7FHYKV0) is loaded once by the Google Tag Manager
   container above. Its Google tag fires on every page load and sends the
   automatic page_view, so nothing is sent here for the initial view. This
   single-page site switches routes through the URL hash, which the container
   does not report, so each route change sends exactly one page_view of its
   own. No page view is ever counted twice. */
function trackView(){
  if (typeof gtag !== 'function') return;
  const h = location.hash.replace('#','');
  const m = /^ch(\d+)$/.exec(h);
  const page = m ? chapterEl(Number(m[1])) : null;
  const hd = page ? page.querySelector('h1') : null;
  gtag('event','page_view',{
    page_path: m ? '/#ch' + Number(m[1]) : '/',
    page_title: hd ? hd.textContent.trim() : document.title,
    page_location: location.href
  });
}
window.addEventListener('hashchange', function(){ show(); trackView(); });

/* only animate the footer credit card while it is on screen */
const credits = document.querySelector('.credits-big');
if (credits && 'IntersectionObserver' in window){
  const io = new IntersectionObserver(function(entries){
    credits.classList.toggle('live', entries[0].isIntersecting);
  }, {threshold:.05});
  io.observe(credits);
} else if (credits){
  credits.classList.add('live');
}

/* reading progress + back to top */
const bar = document.querySelector('.progress');
const toTop = document.querySelector('.totop');
const minibar = document.querySelector('.minibar');
let scrollMax = 1, scrollRaf = 0, scrollIdle = 0;
function measureDoc(){
  const el = document.documentElement;
  scrollMax = Math.max(1, el.scrollHeight - el.clientHeight);
}
function paintScroll(){
  scrollRaf = 0;
  const el = document.documentElement;
  const top = el.scrollTop;
  const onHome = home.style.display !== 'none';
  if (bar) bar.style.transform = onHome ? 'scaleX(0)' : 'scaleX(' + Math.min(1, top / scrollMax) + ')';
  if (toTop) toTop.classList.toggle('on', !onHome && top > 420);
  if (minibar) minibar.classList.toggle('on', onHome && top > 380);
}
function onScroll(){
  if (!scrollRaf) scrollRaf = requestAnimationFrame(paintScroll);
  document.body.classList.add('is-scrolling');
  clearTimeout(scrollIdle);
  scrollIdle = setTimeout(function(){ document.body.classList.remove('is-scrolling'); }, 180);
}
window.addEventListener('scroll', onScroll, {passive:true});
window.addEventListener('resize', measureDoc);
window.addEventListener('load', measureDoc);
measureDoc();
if (toTop) toTop.addEventListener('click', ()=>window.scrollTo({top:0, behavior:'smooth'}));

/* printing a chapter should include its answer key */
window.addEventListener('beforeprint', ()=>{
  document.querySelectorAll('.key').forEach(d=>{ d._wasOpen = d.open; d.open = true; });
});
window.addEventListener('afterprint', ()=>{
  document.querySelectorAll('.key').forEach(d=>{
    if (!d._wasOpen) d.open = false;
    d._wasOpen = undefined;
  });
});
/* =====================================================================
   Study tools: saved progress, keyboard flow, practice test, weak-topic
   drill, formula cards, progress panel, share card, light theme, why-lines.
   Everything is kept in localStorage; nothing is sent anywhere.
   ===================================================================== */
var DATA = JSON.parse(document.getElementById('site-data').textContent);
var EXPL = DATA.expl || {};
var PDF_URL = 'https://drive.google.com/file/d/1TzUup2zFMrTLTt87kQVqq6yKfIyuokWG/view?usp=sharing';
var STORE_KEY = 'ma:v1';

function escH(s){
  return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];
  });
}
function chTitle(n){
  var c = chapters.find(function(x){ return x.n === Number(n); });
  return c ? c.title : ('Chapter ' + n);
}

/* ---------- saved progress ---------- */
var store = {
  d: {answers:{}, cards:{}, mocks:[], last:null, flags:{}, daily:{}, mockState:null},
  load: function(){
    try {
      var raw = localStorage.getItem(STORE_KEY);
      if (raw) {
        var o = JSON.parse(raw);
        if (o && typeof o === 'object') {
          this.d = Object.assign(this.d, o);
          if (!this.d.answers || typeof this.d.answers !== 'object') this.d.answers = {};
          if (!this.d.cards || typeof this.d.cards !== 'object') this.d.cards = {};
          if (!Array.isArray(this.d.mocks)) this.d.mocks = [];
          if (!this.d.flags || typeof this.d.flags !== 'object') this.d.flags = {};
          if (!this.d.daily || typeof this.d.daily !== 'object') this.d.daily = {};
          if (this.d.mockState === undefined) this.d.mockState = null;
        }
      }
    } catch(e) {}
    return this.d;
  },
  save: function(){
    try { localStorage.setItem(STORE_KEY, JSON.stringify(this.d)); } catch(e) {}
  },
  get: function(ch, num){ return this.d.answers[ch + ':' + num] || null; },
  put: function(ch, num, rec){
    this.d.answers[ch + ':' + num] = rec;
    this.d.last = {ch: Number(ch), num: Number(num)};
    this.save();
  },
  chapter: function(n, total){
    var c = chapters.find(function(x){ return x.n === n; });
    var answered = 0, correct = 0;
    if (c) c.items.forEach(function(q){
      var r = store.get(n, q.num);
      if (r) { answered++; if (r.ok) correct++; }
    });
    return {answered: answered, correct: correct, total: total || (c ? c.items.length : 0)};
  },
  totals: function(){
    var answered = 0, correct = 0, touched = 0, total = 0;
    chapters.forEach(function(c){
      var a = 0;
      total += c.items.length;
      c.items.forEach(function(q){
        var r = store.get(c.n, q.num);
        if (r) { a++; answered++; if (r.ok) correct++; }
      });
      if (a) touched++;
    });
    return {answered: answered, correct: correct, touched: touched, total: total,
            mocks: this.d.mocks.length, accuracy: answered ? Math.round(correct / answered * 100) : 0};
  }
};
store.load();

/* ---------- question text size (separate small preference) ---------- */
var TS_KEY = 'ma:textsize';
function getTextSize(){
  var n = 0;
  try { n = parseInt(localStorage.getItem(TS_KEY) || '0', 10); } catch(e){}
  return (n >= 0 && n <= 2) ? n : 0;
}
function applyTextSize(n){
  document.body.classList.toggle('ts-1', n === 1);
  document.body.classList.toggle('ts-2', n === 2);
  document.body.setAttribute('data-ts', String(n));
  document.querySelectorAll('.ts-dec').forEach(function(b){ b.disabled = n === 0; });
  document.querySelectorAll('.ts-inc').forEach(function(b){ b.disabled = n === 2; });
}
function setTextSize(n){
  n = Math.max(0, Math.min(2, n));
  try { localStorage.setItem(TS_KEY, String(n)); } catch(e){}
  applyTextSize(n);
}
document.addEventListener('click', function(e){
  var d = e.target.closest && e.target.closest('.ts-dec');
  var u = e.target.closest && e.target.closest('.ts-inc');
  if (!d && !u) return;
  setTextSize(getTextSize() + (u ? 1 : -1));
});
applyTextSize(getTextSize());

/* ---------- daily goal + streak ---------- */
function dayKey(d){
  d = d || new Date();
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
function addDaily(n){
  var k = dayKey();
  store.d.daily[k] = (store.d.daily[k] || 0) + n;
  store.save();
}
var DAILY_GOAL = 10;
function streakDays(){
  var d = new Date();
  if ((store.d.daily[dayKey(d)] || 0) < DAILY_GOAL) d.setDate(d.getDate() - 1);
  var s = 0;
  while ((store.d.daily[dayKey(d)] || 0) >= DAILY_GOAL) { s++; d.setDate(d.getDate() - 1); }
  return s;
}

/* ---------- restore answered state when a chapter is built ---------- */
function restoreAnswers(sec){
  var m = /^ch(\d+)$/.exec(sec.id || '');
  if (!m) return;
  var ch = Number(m[1]);
  sec.querySelectorAll('.q[data-num]').forEach(function(q){
    var rec = store.get(ch, q.getAttribute('data-num'));
    if (!rec) return;
    var ans = (q.getAttribute('data-ans') || '').split('');
    var group = q.querySelector('.opt-row[data-k]') ? '.opt-row' : '.opt';
    (rec.pick || '').split('').forEach(function(k){
      var o = q.querySelector(group + '[data-k="' + k + '"]');
      if (!o || o.classList.contains('done')) return;
      o.classList.add('done');
      o.classList.add(ans.indexOf(k) !== -1 ? 'is-correct' : 'is-wrong');
    });
    if (rec.ok) {
      q.classList.add('solved');
      showWhy(q);
    } else if (rec.pick) {
      addReveal(q);
    }
    var inp = q.querySelector('.num-input');
    if (inp && rec.val != null) {
      inp.value = rec.val;
      if (rec.ok) {
        inp.classList.add('is-correct');
        var h = q.querySelector('.num-hint');
        if (h) { h.className = 'num-hint ok'; h.textContent = '✓ Correct! Well done.'; }
      }
    }
  });
  paintBar(sec);
}

function paintBar(sec){
  if (!sec) return;
  var m = /^ch(\d+)$/.exec(sec.id || '');
  if (!m) return;
  var n = Number(m[1]);
  var st = store.chapter(n);
  var meta = sec.querySelector('.bar .meta');
  if (meta) meta.textContent = 'Chapter ' + n + '/' + chapters.length + ' · ' + st.answered + '/' + st.total + ' done';
}

function recordFrom(q){
  if (!q) return;
  var ch = q.getAttribute('data-ch'), num = q.getAttribute('data-num');
  if (!ch || !num) return;
  var group = q.querySelector('.opt-row[data-k]') ? '.opt-row' : '.opt';
  var picked = Array.prototype.map.call(q.querySelectorAll(group + '.done'), function(o){
    return o.getAttribute('data-k');
  });
  if (!picked.length) return;
  store.put(ch, num, {pick: picked.join(''), ok: q.classList.contains('solved')});
  addDaily(1);
  paintBar(q.closest('.page'));
  paintCards();
  if (q.classList.contains('solved')) showWhy(q);
}

/* picks made through the normal chapter UI are read back from the DOM, so the
   existing scoring code stays the single source of truth */
document.addEventListener('click', function(e){
  var o = e.target.closest && e.target.closest('.q.pick .opt, .q.pick .opt-row');
  if (o) setTimeout(function(){ recordFrom(o.closest('.q')); }, 0);
});
document.addEventListener('keydown', function(e){
  var inp = e.target.closest && e.target.closest('.num-input');
  if (!inp || e.key !== 'Enter') return;
  setTimeout(function(){
    var q = inp.closest('.q');
    if (!q) return;
    var ok = inp.classList.contains('is-correct');
    store.put(q.getAttribute('data-ch'), q.getAttribute('data-num'), {pick:'', val: inp.value, ok: ok});
    addDaily(1);
    paintBar(q.closest('.page'));
    paintCards();
    if (ok) showWhy(q);
  }, 0);
});

/* ---------- why lines ---------- */
function showWhy(q){
  if (!q || q.querySelector('.q-why')) return;
  var e = EXPL[q.getAttribute('data-ch') + ':' + q.getAttribute('data-num')];
  if (!e) return;
  var box = document.createElement('div');
  box.className = 'q-why';
  box.innerHTML = '<b>Why:</b> ' + e.text;
  (q.querySelector('.q-body') || q).appendChild(box);
}
document.addEventListener('click', function(e){
  var btn = e.target.closest && e.target.closest('.q-reveal');
  if (!btn) return;
  var q = btn.closest('.q');
  if (q) setTimeout(function(){ showWhy(q); }, 0);
});

/* ---------- home: continue strip + card rings ---------- */
function paintCards(){
  document.querySelectorAll('.grid .card').forEach(function(a){
    var m = /^#ch(\d+)$/.exec(a.getAttribute('href') || '');
    if (!m) return;
    var n = Number(m[1]);
    var st = store.chapter(n);
    var p = a.querySelector('.card-prog');
    if (!p) { p = document.createElement('div'); p.className = 'card-prog'; a.appendChild(p); }
    var pct = st.total ? Math.round(st.answered / st.total * 100) : 0;
    a.style.setProperty('--p', pct);
    p.style.setProperty('--p', pct);
    p.classList.toggle('full', st.answered >= st.total && st.total > 0);
    p.innerHTML = '<span class="ring"></span>' +
      (st.answered ? st.answered + '/' + st.total + ' answered' : st.total + ' questions');
  });
  paintFilters();
}
var chapterFilter = 'all';
function paintFilters(){
  var counts = {all: 0, progress: 0, 'new': 0, done: 0, weak: 0};
  var shown = 0;
  document.querySelectorAll('.grid .card').forEach(function(a){
    var m = /^#ch(\d+)$/.exec(a.getAttribute('href') || '');
    if (!m) return;
    var n = Number(m[1]);
    var st = store.chapter(n);
    var cls = st.answered === 0 ? 'new' : (st.answered >= st.total && st.total > 0 ? 'done' : 'progress');
    var weak = st.answered >= 3 && st.correct / st.answered < 0.6;
    var show = chapterFilter === 'all' || (chapterFilter === 'weak' ? weak : cls === chapterFilter);
    a.classList.toggle('is-hidden', !show);
    if (show) shown++;
    counts.all++;
    counts[cls]++;
    if (weak) counts.weak++;
  });
  document.querySelectorAll('.ch-filter').forEach(function(b){
    var f = b.getAttribute('data-f') || 'all';
    var on = f === chapterFilter;
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    var c = b.querySelector('b');
    if (c) c.textContent = counts[f] || 0;
  });
  var empty = document.getElementById('filterEmpty');
  if (empty) empty.hidden = shown > 0;
}
document.addEventListener('click', function(e){
  var b = e.target.closest && e.target.closest('.ch-filter');
  if (!b) return;
  chapterFilter = b.getAttribute('data-f') || 'all';
  paintFilters();
});
function paintGoal(){
  var el = document.getElementById('goal');
  if (!el) return;
  var today = store.d.daily[dayKey()] || 0;
  var pct = Math.min(100, Math.round(today / DAILY_GOAL * 100));
  var st = streakDays();
  el.classList.toggle('done', today >= DAILY_GOAL);
  el.innerHTML = '<div class="goal-top"><b>Daily goal</b><span>' + today + ' of ' + DAILY_GOAL + ' questions today'
    + (st ? ' \u00b7 ' + st + '-day streak' : '') + '</span></div>'
    + '<div class="pbar"><i style="width:' + pct + '%"></i></div>'
    + (today >= DAILY_GOAL ? '<div class="goal-done">Goal reached \u2713</div>' : '');
}
function paintFlags(scope){
  (scope || document).querySelectorAll('.q-flag').forEach(function(b){
    var q = b.closest('.q');
    if (!q) return;
    var on = !!store.d.flags[q.getAttribute('data-ch') + ':' + q.getAttribute('data-num')];
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}
document.addEventListener('click', function(e){
  var b = e.target.closest && e.target.closest('.q-flag');
  if (!b) return;
  var q = b.closest('.q');
  if (!q) return;
  var key = q.getAttribute('data-ch') + ':' + q.getAttribute('data-num');
  if (store.d.flags[key]) delete store.d.flags[key]; else store.d.flags[key] = 1;
  store.save();
  paintFlags(q.closest('.page') || document);
});
function paintHome(){
  paintCards();
  paintGoal();
  var tot = store.totals();
  var allPct = tot.total ? Math.round(tot.answered / tot.total * 100) : 0;
  if (minibar){
    minibar.style.setProperty('--p', allPct);
    var mc = minibar.querySelector('.mb-count');
    var mp = minibar.querySelector('.mb-pct');
    if (mc) mc.textContent = tot.answered + ' / ' + tot.total;
    if (mp) mp.textContent = allPct + '% done';
  }
  var cont = document.getElementById('cont');
  if (!cont) return;
  var last = store.d.last;
  if (!last) { cont.classList.remove('on'); return; }
  var link = cont.querySelector('a');
  var txt = cont.querySelector('.cont-txt');
  var rec = store.get(last.ch, last.num);
  if (!rec) { cont.classList.remove('on'); return; }
  var st = store.chapter(last.ch);
  cont.style.setProperty('--p', st.total ? Math.round(st.answered / st.total * 100) : 0);
  cont.classList.add('on');
  link.setAttribute('href', '#ch' + last.ch + 'q' + last.num);
  txt.innerHTML = '<b>Chapter ' + last.ch + ' · Q' + last.num + '</b><em>' + escH(chTitle(last.ch)) + '</em>';
}

/* ---------- keyboard flow ---------- */
function currentQuestion(sec){
  var qs = Array.prototype.slice.call(sec.querySelectorAll('.q'));
  var best = null, dist = 1e9;
  qs.forEach(function(q){
    var r = q.getBoundingClientRect();
    if (r.bottom < 90 || r.top > window.innerHeight) return;
    var d = Math.abs(r.top - 96);
    if (d < dist) { dist = d; best = q; }
  });
  return best || qs[0] || null;
}
document.addEventListener('keydown', function(e){
  var t = e.target;
  if (!t || t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  var sec = document.querySelector('.page.active');
  if (!sec || !/^ch\d+$/.test(sec.id || '')) return;
  var k = e.key;
  if (k === 'Escape') {
    var open = sec.querySelector('details.key[open]');
    if (open) { open.open = false; e.preventDefault(); }
    return;
  }
  var q = currentQuestion(sec);
  if (!q) return;
  if (/^[1-4]$/.test(k)) {
    var letter = 'ABCD'[Number(k) - 1];
    var opt = q.querySelector('.opt[data-k="' + letter + '"]');
    if (opt && !opt.classList.contains('done')) { e.preventDefault(); pickOption(opt); }
    return;
  }
  var low = k.toLowerCase();
  if (low === 'r') {
    var btn = q.querySelector('.q-reveal');
    if (btn && !btn.disabled) { e.preventDefault(); revealAnswer(q); showWhy(q); }
    return;
  }
  if (low === 'j' || low === 'k') {
    var qs = Array.prototype.slice.call(sec.querySelectorAll('.q'));
    var i = qs.indexOf(q) + (low === 'j' ? 1 : -1);
    if (i >= 0 && i < qs.length) {
      e.preventDefault();
      qs[i].scrollIntoView({block:'start'});
      qs[i].classList.add('flash');
      setTimeout(function(){ qs[i].classList.remove('flash'); }, 1900);
    }
  }
});

/* ---------- tool pages ---------- */
var tools = {};
function toolEl(kind){
  if (tools[kind]) return tools[kind];
  var head = {
    mock: ['Practice test', 'Pick the chapters, set the clock, and answer without the keys showing. Scored when you submit.'],
    progress: ['My progress', 'Saved in this browser only — nothing leaves your device.']
  }[kind];
  var sec = document.createElement('section');
  sec.className = 'page view toolpage';
  sec.id = kind;
  sec.innerHTML = '<div class="tool-top"><a class="back" href="#home" style="display:inline-flex;align-items:center;gap:7px;'
    + 'font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#8a8a93">'
    + '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
    + '<path d="M15 18l-6-6 6-6"/></svg>All chapters</a>'
    + '</div>'
    + '<h1>' + head[0] + '</h1><p class="sub">' + head[1] + '</p><div class="mk-body"></div>';
  root.appendChild(sec);
  tools[kind] = sec;
  if (kind === 'mock') initMock(sec);
  if (kind === 'progress') initProgress(sec);
  return sec;
}

/* ---------- practice test ---------- */
var pendingDrill = null;
var pendingRetry = null;
function initMock(sec){
  sec._body = sec.querySelector('.mk-body');
  sec._running = false;
  sec._paused = false;
}
function mockEnter(sec){
  if (pendingDrill) {
    var d = pendingDrill; pendingDrill = null;
    startMock(sec, {chapters: d, count: 20, mins: 25});
    return;
  }
  if (pendingRetry) {
    var r = pendingRetry; pendingRetry = null;
    startMock(sec, {items: r, mins: Math.max(5, Math.ceil(r.length * 1.5)), retry: true});
    return;
  }
  if (!sec._running) {
    var saved = store.d.mockState;
    if (saved && saved.items && saved.items.length) startMock(sec, {resume: saved});
    else renderMockSetup(sec);
  }
}
function renderMockSetup(sec){
  var opts = chapters.map(function(c){
    return '<option value="' + c.n + '">' + c.n + '. ' + escH(c.title) + '</option>';
  }).join('');
  sec._body.innerHTML =
    '<div class="mk-setup">'
    + '<label>From chapter<select class="mk-from">' + opts + '</select></label>'
    + '<label>To chapter<select class="mk-to">' + opts + '</select></label>'
    + '<label>Questions<select class="mk-n"><option>10</option><option selected>20</option><option>30</option><option>40</option></select></label>'
    + '<label>Time<select class="mk-t"><option value="10">10 min</option><option value="20">20 min</option><option value="30" selected>30 min</option><option value="45">45 min</option></select></label>'
    + '</div>'
    + '<div class="mk-opts">'
    + '<label><input type="checkbox" class="mk-only-new"> Only unanswered questions</label>'
    + '<label><input type="checkbox" class="mk-shuffle" checked> Shuffle question order</label>'
    + '</div>'
    + '<p class="mk-msg" hidden></p>'
    + '<div class="mk-actions"><button class="btn-red mk-start" type="button">Start test</button>'
    + '<button class="btn-ghost2 mk-weak" type="button">Drill my weak chapters</button></div>'
    + '<p class="mk-sub">Answers stay hidden until you submit. The weak drill takes your three lowest-accuracy chapters.</p>';
  sec._body.querySelector('.mk-to').value = String(chapters.length);
  sec._body.querySelector('.mk-start').onclick = function(){
    var a = Number(sec._body.querySelector('.mk-from').value);
    var b = Number(sec._body.querySelector('.mk-to').value);
    if (a > b) { var t = a; a = b; b = t; }
    startMock(sec, {from: a, to: b,
      count: Number(sec._body.querySelector('.mk-n').value),
      mins: Number(sec._body.querySelector('.mk-t').value),
      onlyNew: sec._body.querySelector('.mk-only-new').checked,
      shuffle: sec._body.querySelector('.mk-shuffle').checked});
  };
  sec._body.querySelector('.mk-weak').onclick = function(){
    var w = weakList().slice(0, 3).map(function(x){ return x.ch.n; });
    if (!w.length) { startMock(sec, {from: 1, to: chapters.length, count: 20, mins: 30}); return; }
    startMock(sec, {chapters: w, count: 20, mins: 25});
  };
}
function shuffle(a){
  for (var i = a.length - 1; i > 0; i--) {
    var j = Math.floor(Math.random() * (i + 1));
    var t = a[i]; a[i] = a[j]; a[j] = t;
  }
  return a;
}
function mqHtml(ch, q, i){
  return '<article class="q fade in mkq" data-ch="' + ch + '" data-num="' + q.num + '" data-mi="' + i + '" data-ans="' + (q.ans || '') + '">'
    + '<div class="q-head"><span class="q-no">' + (i + 1) + '</span>'
    + (q.title ? '<h2 class="q-title">' + q.title + '</h2>' : '') + '</div>'
    + '<div class="q-body">' + q.body + '</div>'
    + '<div class="q-meta">Chapter ' + ch + ' · PDF page ' + q.page + '</div></article>';
}
function findQ(ch, num){
  var c = chapters.find(function(x){ return x.n === Number(ch); });
  if (!c) return null;
  return c.items.find(function(q){ return Number(q.num) === Number(num); }) || null;
}
function mcqOk(q){
  return !!q && q.body.indexOf('class="opt') !== -1 && q.body.indexOf('tf-table') === -1 && !!q.ans;
}
function startMock(sec, conf){
  var list = [];
  if (conf.resume) {
    conf.resume.items.forEach(function(it){
      var q = findQ(it.ch, it.num);
      if (mcqOk(q)) list.push({ch: Number(it.ch), q: q});
    });
  } else if (conf.items) {
    conf.items.forEach(function(x){
      if (!mcqOk(x.q)) return;
      if (list.some(function(y){ return y.ch === x.ch && y.q.num === x.q.num; })) return;
      list.push(x);
    });
    shuffle(list);
  } else {
    var pool = [];
    chapters.forEach(function(c){
      if (conf.chapters) {
        if (conf.chapters.indexOf(c.n) === -1) return;
      } else if (c.n < conf.from || c.n > conf.to) return;
      c.items.forEach(function(q){
        if (!mcqOk(q)) return;
        if (conf.onlyNew && store.get(c.n, q.num)) return;
        pool.push({ch: c.n, q: q});
      });
    });
    if (conf.shuffle !== false) shuffle(pool);
    list = pool.slice(0, Math.min(conf.count, pool.length));
  }
  if (!list.length) {
    if (!conf.resume) {
      var msg = sec._body.querySelector('.mk-msg');
      if (msg) {
        msg.hidden = false;
        msg.textContent = conf.onlyNew
          ? 'There are no unanswered questions in that range. Turn off "Only unanswered questions", widen the chapters, or reset progress.'
          : 'No practice questions in that range.';
      }
    }
    return;
  }
  sec._running = true;
  sec._paused = false;
  sec._list = list;
  sec._left = conf.resume ? Math.max(60, Number(conf.resume.left) || 0) : conf.mins * 60;
  sec._body.innerHTML =
    '<div class="mk-bar"><span>Time left <b class="mk-clock">--:--</b></span>'
    + '<span class="mk-count">0 / ' + list.length + ' answered</span>'
    + '<button class="btn-ghost2 mk-pause" type="button">Pause</button>'
    + '<button class="btn-ghost2 mk-submit" type="button">Submit</button></div>'
    + '<div class="mk-qs">' + list.map(function(x, i){ return mqHtml(x.ch, x.q, i); }).join('') + '</div>';
  var qs = sec._body.querySelector('.mk-qs');
  qs.addEventListener('click', function(e){
    var o = e.target.closest && e.target.closest('.opt');
    if (!o || !sec._running) return;
    var q = o.closest('.q');
    var ans = (q.getAttribute('data-ans') || '').split('');
    if (ans.length > 1) o.classList.toggle('sel');
    else {
      Array.prototype.forEach.call(q.querySelectorAll('.opt'), function(x){ x.classList.remove('sel'); });
      o.classList.add('sel');
    }
    var done = Array.prototype.filter.call(sec._body.querySelectorAll('.q'), function(qq){
      return qq.querySelector('.opt.sel');
    }).length;
    sec._body.querySelector('.mk-count').textContent = done + ' / ' + list.length + ' answered';
    saveMockState(sec);
  });
  sec._body.querySelector('.mk-submit').onclick = function(){ submitMock(sec); };
  sec._body.querySelector('.mk-pause').onclick = function(){ togglePause(sec); };
  if (conf.resume) {
    var picks = conf.resume.picks || {};
    Object.keys(picks).forEach(function(i){
      var el = sec._body.querySelector('.q[data-mi="' + i + '"]');
      if (!el) return;
      String(picks[i] || '').split('').forEach(function(k){
        var o = el.querySelector('.opt[data-k="' + k + '"]');
        if (o) o.classList.add('sel');
      });
    });
    var doneN = Array.prototype.filter.call(sec._body.querySelectorAll('.q'), function(qq){
      return qq.querySelector('.opt.sel');
    }).length;
    var cnt = sec._body.querySelector('.mk-count');
    if (cnt) cnt.textContent = doneN + ' / ' + list.length + ' answered';
    if (conf.resume.paused) togglePause(sec);
  }
  clearInterval(sec._clock);
  paintClock(sec);
  saveMockState(sec);
  sec._clock = setInterval(function(){
    if (!document.body.contains(sec) || !sec._running) { clearInterval(sec._clock); return; }
    if (sec._paused) return;
    sec._left--;
    if (sec._left <= 0) { clearInterval(sec._clock); submitMock(sec); return; }
    paintClock(sec);
    saveMockState(sec);
  }, 1000);
}
function togglePause(sec){
  if (!sec._running) return;
  sec._paused = !sec._paused;
  var qs = sec._body.querySelector('.mk-qs');
  if (qs) qs.classList.toggle('paused', sec._paused);
  var b = sec._body.querySelector('.mk-pause');
  if (b) { b.textContent = sec._paused ? 'Resume' : 'Pause'; b.classList.toggle('on', sec._paused); }
  saveMockState(sec);
}
function saveMockState(sec){
  if (!sec || !sec._running || !sec._list) return;
  var picks = {};
  sec._list.forEach(function(x, i){
    var el = sec._body.querySelector('.q[data-mi="' + i + '"]');
    if (!el) return;
    var p = Array.prototype.map.call(el.querySelectorAll('.opt.sel'), function(o){ return o.getAttribute('data-k'); }).join('');
    if (p) picks[i] = p;
  });
  store.d.mockState = {
    items: sec._list.map(function(x){ return {ch: x.ch, num: x.q.num}; }),
    picks: picks,
    left: Math.max(0, sec._left),
    paused: !!sec._paused
  };
  store.save();
}
function paintClock(sec){
  var el = sec._body.querySelector('.mk-clock');
  if (!el) return;
  var m = Math.max(0, Math.floor(sec._left / 60));
  var s = Math.max(0, sec._left % 60);
  el.textContent = (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  el.classList.toggle('warn', sec._left < 60);
}
function submitMock(sec){
  if (!sec._running) return;
  sec._running = false;
  sec._paused = false;
  clearInterval(sec._clock);
  store.d.mockState = null;
  var by = new Map(), score = 0, missed = [], review = [];
  function optText(el, k){
    if (!el) return '';
    var o = el.querySelector('.opt[data-k="' + k + '"], .opt-row[data-k="' + k + '"]');
    if (!o) return '';
    var v = o.querySelector('.opt-v');
    var t = (v ? v.textContent : o.textContent) || '';
    return t.replace(/\s+/g, ' ').trim();
  }
  function ansText(el, ks){
    if (!ks.length) return '';
    return ks.map(function(k){
      var t = optText(el, k);
      return '<b>' + escH(k) + '</b>' + (t ? ' — ' + escH(t) : '');
    }).join('; ');
  }
  sec._list.forEach(function(x, i){
    var el = sec._body.querySelector('.q[data-mi="' + i + '"]');
    var ans = (x.q.ans || '').split('');
    var picked = el ? Array.prototype.map.call(el.querySelectorAll('.opt.sel, .opt-row.sel'), function(o){ return o.getAttribute('data-k'); }) : [];
    var ok = picked.length === ans.length && picked.every(function(k){ return ans.indexOf(k) !== -1; });
    if (ok) score++; else missed.push({ch: x.ch, num: x.q.num});
    var r = by.get(x.ch) || {total: 0, correct: 0};
    r.total++; if (ok) r.correct++;
    by.set(x.ch, r);
    var qtext = '';
    if (el) {
      var te = el.querySelector('.q-title');
      if (te) qtext = te.textContent || '';
      if (!qtext) {
        var be = el.querySelector('.q-body');
        if (be) qtext = be.textContent || '';
      }
    }
    qtext = qtext.replace(/\s+/g, ' ').trim();
    if (qtext.length > 190) qtext = qtext.slice(0, 187).replace(/\s+\S*$/, '') + '…';
    review.push({ch: x.ch, num: x.q.num, ok: ok, picked: picked, qtext: qtext,
      yours: ansText(el, picked), correct: ansText(el, ans)});
  });
  var total = sec._list.length;
  var pct = Math.round(score / total * 100);
  store.d.mocks.push({t: Date.now(), score: score, total: total,
    by: Array.from(by, function(e){ return {ch: e[0], correct: e[1].correct, total: e[1].total}; })});
  if (store.d.mocks.length > 20) store.d.mocks = store.d.mocks.slice(-20);
  store.save();
  addDaily(total);
  var rows = Array.from(by).sort(function(a, b){ return a[0] - b[0]; }).map(function(e){
    return '<tr><td>' + e[0] + '. ' + escH(chTitle(e[0])) + '</td><td>' + e[1].correct + '/' + e[1].total + '</td></tr>';
  }).join('');
  var revHtml = review.map(function(rv, i){
    var tag = rv.ok ? 'Correct' : (rv.picked.length ? 'Review' : 'Not answered');
    var cls = rv.ok ? 'ok' : (rv.picked.length ? 'bad' : 'skip');
    var yoursCls = rv.ok ? 'good' : (rv.picked.length ? 'bad' : '');
    return '<li class="mk-rv-item ' + cls + '">'
      + '<div class="mk-rv-head"><span class="mk-rv-n">Q' + (i + 1) + '</span>'
      + '<span class="mk-rv-ref">Ch ' + rv.ch + ' · Q' + rv.num + '</span>'
      + '<span class="mk-rv-tag">' + tag + '</span></div>'
      + (rv.qtext ? '<p class="mk-rv-q">' + escH(rv.qtext) + '</p>' : '')
      + '<div class="mk-rv-ans">'
      + '<span class="mk-rv-yours ' + yoursCls + '">Your answer: '
      + (rv.picked.length ? rv.yours : 'Not answered') + '</span>'
      + '<span class="mk-rv-correct">Correct answer: ' + (rv.correct || '—') + '</span>'
      + '<a class="mk-rv-link" href="#ch' + rv.ch + 'q' + rv.num + '">Open question →</a>'
      + '</div></li>';
  }).join('');
  var reviewBox = '<details class="mk-rev" open><summary>Review answers <span>' + total + ' question' + (total === 1 ? '' : 's') + '</span></summary>'
    + '<ol class="mk-rv-list">' + revHtml + '</ol></details>';
  sec._body.innerHTML =
    '<div class="mk-result"><div class="mk-score">' + pct + '% <span>' + score + ' of ' + total + ' correct</span></div>'
    + '<p class="mk-sub">' + new Date().toLocaleString() + '</p>'
    + (rows ? '<table class="mk-table"><tr><th>Chapter</th><th>Correct</th></tr>' + rows + '</table>' : '')
    + (missed.length ? '<p class="mk-sub" style="margin-top:16px">Worth another look</p><div class="missed">'
        + missed.map(function(m){ return '<a href="#ch' + m.ch + 'q' + m.num + '">Ch ' + m.ch + ' · Q' + m.num + '</a>'; }).join('')
        + '</div>' : '<p class="mk-sub" style="margin-top:16px">Clean sheet — every question right.</p>')
    + '</div>'
    + reviewBox
    + '<div class="mk-actions"><button class="btn-red mk-again" type="button">Another test</button>'
    + '<a class="btn-ghost2" href="#progress">My progress</a></div>';
  sec._body.querySelector('.mk-again').onclick = function(){ renderMockSetup(sec); };
}

/* ---------- weak topics ---------- */
function weakList(){
  var out = [];
  chapters.forEach(function(c){
    var st = store.chapter(c.n);
    if (st.answered < 3) return;
    out.push({ch: c, answered: st.answered, correct: st.correct, rate: st.correct / st.answered});
  });
  out.sort(function(a, b){ return a.rate - b.rate; });
  return out;
}

function mistakeList(){
  var out = [];
  chapters.forEach(function(c){
    c.items.forEach(function(q){
      var r = store.get(c.n, q.num);
      if (r && r.ok === false) out.push({ch: c.n, q: q});
    });
  });
  return out;
}

/* ---------- progress panel ---------- */
function initProgress(sec){ sec._body = sec.querySelector('.mk-body'); }
function progressEnter(sec){ renderProgress(sec); }
function renderProgress(sec){
  var t = store.totals();
  var weak = weakList();
  var rows = chapters.map(function(c){
    var st = store.chapter(c.n);
    var pct = st.total ? Math.round(st.answered / st.total * 100) : 0;
    return '<tr><td>' + c.n + '. ' + escH(c.title) + '</td><td style="width:38%"><div class="pbar"><i style="width:' + pct + '%"></i></div></td>'
      + '<td>' + st.answered + '/' + st.total + '</td><td>' + (st.answered ? Math.round(st.correct / st.answered * 100) + '%' : '—') + '</td></tr>';
  }).join('');
  var mocks = store.d.mocks.slice(-5).reverse().map(function(m){
    return '<tr><td>' + new Date(m.t).toLocaleDateString() + '</td><td>' + m.score + '/' + m.total + '</td><td>' + Math.round(m.score / m.total * 100) + '%</td></tr>';
  }).join('');
  var misses = mistakeList();
  var missChips = misses.slice(0, 40).map(function(m){
    return '<a href="#ch' + m.ch + 'q' + m.q.num + '">Ch ' + m.ch + ' \u00b7 Q' + m.q.num + '</a>';
  }).join('')
    + (misses.length > 40 ? '<span class="mk-sub" style="align-self:center;margin:0">+' + (misses.length - 40) + ' more</span>' : '');
  var flagKeys = Object.keys(store.d.flags || {});
  flagKeys.sort(function(a, b){
    var x = a.split(':').map(Number), y = b.split(':').map(Number);
    return x[0] - y[0] || x[1] - y[1];
  });
  var flagChips = flagKeys.map(function(k){
    var p = k.split(':');
    return '<a href="#ch' + p[0] + 'q' + p[1] + '">Ch ' + p[0] + ' \u00b7 Q' + p[1] + '</a>';
  }).join('');
  sec._body.innerHTML =
    '<div class="pm-hero">'
    + '<div class="pm-ring" style="--p:' + t.accuracy + '"><div><b>' + t.accuracy + '%</b><span>Accuracy</span></div></div>'
    + '<div class="pm-kpis">'
    + '<div class="pm-kpi"><b>' + t.answered + '</b><span>Answered</span></div>'
    + '<div class="pm-kpi"><b>' + t.touched + '/' + chapters.length + '</b><span>Chapters</span></div>'
    + '<div class="pm-kpi"><b>' + t.mocks + '</b><span>Tests</span></div>'
    + '</div></div>'
    + '<div class="mk-result"><div class="mk-score" style="font-size:22px">Weak topics</div>'
    + (weak.length ? '<p class="mk-sub">Lowest accuracy first, out of the chapters you have tried.</p>'
        + '<table class="mk-table"><tr><th>Chapter</th><th>Score</th></tr>'
        + weak.slice(0, 5).map(function(w){
            return '<tr><td>' + w.ch.n + '. ' + escH(w.ch.title) + '</td><td>' + Math.round(w.rate * 100) + '% <span style="color:#8a8a93">(' + w.correct + '/' + w.answered + ')</span></td></tr>';
          }).join('') + '</table>'
        + '<div class="mk-actions"><button class="btn-red drill" type="button">Drill my weakest 3</button></div>'
      : '<p class="mk-sub">Answer a few questions in any chapter and your weakest topics will show up here.</p>')
    + '</div>'
    + '<div class="mk-result"><div class="mk-score" style="font-size:22px">Mistakes</div>'
    + (misses.length
        ? '<p class="mk-sub">' + misses.length + ' question' + (misses.length === 1 ? '' : 's') + ' answered wrong. Review them or retry them as a test.</p>'
          + '<div class="missed">' + missChips + '</div>'
          + '<div class="mk-actions"><button class="btn-red retry-missed" type="button">Retry these</button></div>'
        : '<p class="mk-sub">No mistakes saved yet. Anything you get wrong shows up here.</p>')
    + '</div>'
    + '<div class="mk-result"><div class="mk-score" style="font-size:22px">Flagged</div>'
    + (flagChips
        ? '<p class="mk-sub">Questions you bookmarked. Click the flag on any question to add or remove it.</p><div class="missed">' + flagChips + '</div>'
        : '<p class="mk-sub">No flagged questions yet. Tap the flag on any question to save it for later.</p>')
    + '</div>'
    + '<div class="mk-result"><div class="mk-score" style="font-size:22px">By chapter</div>'
    + '<table class="mk-table"><tr><th>Chapter</th><th></th><th>Done</th><th>Score</th></tr>' + rows + '</table></div>'
    + (mocks ? '<div class="mk-result"><div class="mk-score" style="font-size:22px">Recent tests</div>'
        + '<table class="mk-table"><tr><th>Date</th><th>Score</th><th>%</th></tr>' + mocks + '</table></div>' : '')
    + '<div class="mk-actions"><button class="btn-ghost2 reset" type="button">Reset progress</button></div>';
  var drill = sec._body.querySelector('.drill');
  if (drill) drill.onclick = function(){
    pendingDrill = weak.slice(0, 3).map(function(w){ return w.ch.n; });
    location.hash = '#mock';
  };
  var retry = sec._body.querySelector('.retry-missed');
  if (retry) retry.onclick = function(){
    var items = mistakeList().filter(function(m){ return mcqOk(m.q); });
    if (!items.length) return;
    pendingRetry = items;
    location.hash = '#mock';
  };
  sec._body.querySelector('.reset').onclick = function(){
    if (!confirm('Clear every saved answer and test result on this device?')) return;
    store.d.answers = {}; store.d.mocks = []; store.d.cards = {}; store.d.last = null;
    store.d.daily = {}; store.d.mockState = null;
    store.save();
    renderProgress(sec);
    paintCards();
    paintHome();
  };
}

const _show = show;
show = function(){ _show(); measureDoc(); paintScroll(); };
show();
'''

# Short "why" lines shown under a revealed answer, keyed "chapter:question".
# Only questions that can be explained from their own stem are listed; the rest
# keep the existing "use the PDF" advice.
EXPLANATIONS = {
    '1:3': {'text': 'Cost and management accounting is there to plan, control and ' \
            'support decisions. Research and development is a business function, ' \
            'not one of the three purposes of management information.'},
    '1:4': {'text': 'Control means monitoring actual performance against the plan and ' \
            'taking action when it drifts off course. Choosing between alternatives ' \
            'is decision-making, and setting a plan for a future period is planning.'},
    '3:1': {'text': 'Annual demand is 12,500 x 4 = 50,000 units and the holding cost is ' \
            '10% x $15 = $1.50 per unit a year. EOQ = sqrt(2 x 20 x 50,000 / 1.50) ' \
            '= 1,155 units.'},
    '3:4': {'text': 'Holding cost is 8% x $40 = $3.20 a unit a year. EOQ = ' \
            'sqrt(2 x 160 x 9,000 / 3.20) = 949 units.'},
    '4:1': {'text': 'Indirect labour supports production without working on the product ' \
            'itself. Maintenance workers keep the factory running but never touch ' \
            'the shoes, so their wages are an overhead; machinists, bricklayers and ' \
            'assembly workers are direct labour.'},
    '4:2': {'text': 'Idle time is time that is paid for but not worked - a machine ' \
            'breakdown or waiting for work. It is treated as a production overhead, ' \
            'not as direct labour, so it is not charged to the product as labour cost.'},
    '4:4': {'text': 'The overtime premium is the extra paid on top of the normal ' \
            'hourly rate for hours beyond the basic week. The basic hours are still ' \
            'paid at the normal rate; only the premium is usually treated as overhead.'},
    '5:2': {'text': 'Overhead absorbed = 30,000 actual machine hours x $3.50 = $105,000. ' \
            'Actual overhead was $108,875, so $3,875 was not absorbed: under-absorbed ' \
            'by $3,875.'},
    '6:2': {'text': 'Stock rose by 200 units (2,000 produced - 1,800 sold) and each unit ' \
            'carries $3 of fixed overhead. Absorption profit therefore includes 200 x ' \
            '$3 = $600 that marginal costing would carry forward in inventory, so the ' \
            'marginal profit is $3,600 - $600 = $3,000.'},
}

def page_html(ch):
    return ''

# build chapter markup server-side? No - generated in JS from JSON for size.
site_data = {
    'chapters': [{'n': c['n'], 'title': c['title'], 'items': c['items']} for c in chapters],
    'imgs': data_uris,
    'expl': EXPLANATIONS,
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
      <span class="card-line"><i></i></span>
    </a>''' for i, c in enumerate(chapters))

ticker_items = ''.join(
    f'<span>{c["n"]:02d} · {esc(c["title"].split(",")[0][:34])}</span>' for c in chapters)
ticker = ticker_items * 2

ICON = ("data:image/svg+xml,"
        "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
        "%3Crect width='64' height='64' rx='14' fill='%230b0b0d'/%3E"
        "%3Cpath d='M14 48V16l18 21 18-21v32h-8V32L32 43 22 32v16z' fill='%23ff3b4d'/%3E"
        "%3C/svg%3E")

GA_CONTAINER = 'GTM-W6643F8T'

TRACKING = f'''<!-- Google Tag Manager -->
<script>(function(w,d,s,l,i){{w[l]=w[l]||[];w[l].push({{'gtm.start':
new Date().getTime(),event:'gtm.js'}});var f=d.getElementsByTagName(s)[0],
j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=
'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);
}})(window,document,'script','dataLayer','{GA_CONTAINER}');</script>
<!-- End Google Tag Manager -->
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
</script>'''

TRACKING_BODY = f'''<!-- Google Tag Manager (noscript) -->
<noscript><iframe src="https://www.googletagmanager.com/ns.html?id={GA_CONTAINER}"
height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>
<!-- End Google Tag Manager (noscript) -->'''

# hosted pages keep the chapter data inline but leave the ~1 MB diagram payload
# to questions-images.json; the downloadable single-file copy keeps everything
# inline so it still works offline from one file
hosted_json = json.dumps({'chapters': site_data['chapters'], 'expl': site_data['expl']}, separators=(',', ':'))
inline_json = json.dumps(site_data, separators=(',', ':'))
images_json = json.dumps({'imgs': data_uris}, separators=(',', ':'))

html_doc = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ACCA MA — Complete Studyhub Questions by MEOW</title>
<link rel="icon" type="image/svg+xml" href="{ICON}">
<link rel="icon" type="image/png" sizes="512x512" href="/favicon.png">
<link rel="apple-touch-icon" href="/favicon.png">
<meta name="description" content="All ACCA MA Studyhub questions, chapter by chapter, with a collapsible answer key at the end of every chapter.">
<link rel="canonical" href="{SITE_URL}/">
<meta name="theme-color" content="#0a0a0b">
<meta property="og:type" content="website">
<meta property="og:site_name" content="ACCA MA Studyhub Questions by MEOW">
<meta property="og:title" content="ACCA MA \u2014 Complete Studyhub Questions by MEOW">
<meta property="og:description" content="26 chapters, 370 questions and chapter-wise answer keys.">
<meta property="og:url" content="{SITE_URL}/">
<meta property="og:image" content="{SITE_URL}/og-home.jpg">
<meta property="og:image:secure_url" content="{SITE_URL}/og-home.jpg">
<link rel="image_src" href="{SITE_URL}/og-home.jpg">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Homepage of ACCA MA Studyhub Questions by MEOW">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{SITE_URL}/og-home.jpg">
<meta name="twitter:title" content="ACCA MA \u2014 Complete Studyhub Questions by MEOW">
<meta name="twitter:description" content="26 chapters, 370 questions and chapter-wise answer keys.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto:wght@300;400;500;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
{TRACKING}
</head>
<body>
{TRACKING_BODY}

<div class="shapes" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>

<div id="home" class="home">
  <div class="aura"><span></span><span></span></div>
  <div class="grain"></div>
  <div class="wrap">
    <div class="topbar">
      <div class="topbar-in">
        <a class="brand" href="#home" aria-label="All credits to MEOW">
          <span class="brand-txt">All credits to</span>
          <span class="brand-name" aria-hidden="true"><b>M</b><b>E</b><b>O</b><b>W</b></span></a>
        <div class="hud">
          <span class="stat"><b>{len(chapters)}</b><span>Chapters</span></span>
          <span class="stat"><b>{total}</b><span>Questions</span></span>
          <span class="stat"><b>{len(chapters)}</b><span>Answer keys</span></span>
          <span class="pill"><b>Free</b>&nbsp;·&nbsp;No sign-in</span>
        </div>
      </div>
    </div>
    <div class="hero">
      <div class="hero-main">
        <h1>Complete<br>Studyhub<br><em>Questions</em><br><span class="out">Chapter Wise</span></h1>
        <p class="sub">The answers are at the end of each chapter.</p>
        <div class="credit">
          <span class="label">All credits to</span>
          <span class="name"><b>M</b><b>E</b><b>O</b><b>W</b></span>
        </div>
      </div>
      <aside class="hero-side">
        <div class="cont" id="cont"><a href="#home">
          <span class="cont-ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg></span>
          <span class="cont-body">
            <span class="cont-k">Continue where you left off</span>
            <span class="cont-txt"></span>
            <span class="cont-bar"><i></i></span>
          </span>
          <span class="go">Resume →</span>
        </a></div>
        <div class="goal" id="goal"></div>
        <a class="side-pdf" href="https://drive.google.com/file/d/1TzUup2zFMrTLTt87kQVqq6yKfIyuokWG/view?usp=sharing"
           target="_blank" rel="noopener">
          <span class="sp-ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>
            <path d="M14 3v5h5M9 13h6M9 17h4"/></svg></span>
          <span class="sp-body">
            <span class="sp-k">PDF</span>
            <b>Studyhub Questions PDF</b>
            <span class="sp-desc">Opens in Google Drive</span>
          </span>
          <span class="sp-go" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"
            stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>
        </a>
      </aside>
    </div>

    <div class="marquee" id="chapters"><div class="marquee-track">{ticker}</div></div>

    <div class="chapters">
      <div class="chapters-head">
        <h2><span class="sec-no">01</span>Chapters</h2>
        <span class="count">{len(chapters)} chapters · {total} questions</span>
      </div>
      <div class="ch-filters" role="group" aria-label="Filter chapters">
        <button class="ch-filter on" type="button" data-f="all" aria-pressed="true">All <b>0</b></button>
        <button class="ch-filter" type="button" data-f="progress" aria-pressed="false">In progress <b>0</b></button>
        <button class="ch-filter" type="button" data-f="new" aria-pressed="false">Not started <b>0</b></button>
        <button class="ch-filter" type="button" data-f="done" aria-pressed="false">Done <b>0</b></button>
        <button class="ch-filter" type="button" data-f="weak" aria-pressed="false" title="Under 60% correct in a chapter with 3 or more answers">Weak <b>0</b></button>
      </div>
      <p class="filter-empty" id="filterEmpty" hidden>No chapters in this filter yet. Answer a few questions and check again.</p>
      <div class="grid">
{cards}
      </div>
    </div>

    <div class="tools" id="tools">
      <div class="tools-head">
        <h2><span class="sec-no">02</span>Study tools</h2>
        <span class="count">Practice, drill, revise</span>
      </div>
      <div class="tools-grid">
        <a class="tool" href="#mock">
          <span class="tool-no">01</span>
          <b>Practice test</b>
          <span class="tdesc">Timed mock over any chapters, scored when you submit.</span>
          <span class="tool-arrow" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"
            stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>
        </a>
        <a class="tool" href="#progress">
          <span class="tool-no">02</span>
          <b>My progress</b>
          <span class="tdesc">What you have answered, accuracy by chapter, weak topics.</span>
          <span class="tool-arrow" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"
            stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>
        </a>
      </div>
    </div>

    <footer class="site">
      <div class="credits-big">
        <span class="cb-aurora" aria-hidden="true"></span>
        <span class="cb-ring" aria-hidden="true"></span>
        <span class="sparkles" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span>
        <span class="cb-dust" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span>
        <span class="cb-label">All credits to</span>
        <span class="cb-name"><b style="--li:0">M</b><b style="--li:1">E</b><b style="--li:2">O</b><b style="--li:3">W</b></span>
        <span class="cb-note">Compiled &amp; shared by MEOW</span>
        <a class="ig-link" href="https://instagram.com/itsonlymmmm" target="_blank"
           rel="noopener noreferrer" aria-label="MEOW on Instagram, @itsonlymmmm">
          <span class="ig-ic" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
                 stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="5.4"/>
              <circle cx="12" cy="12" r="4.2"/>
              <circle cx="17.2" cy="6.8" r="1.1" fill="currentColor" stroke="none"/>
            </svg>
          </span>
          <span class="ig-txt">@itsonlymmmm</span>
        </a>
      </div>
      <div class="foot-row">
        <span>ACCA MA · Studyhub Questions</span>
        <span>Answers hidden · Chapter wise</span>
      </div>
    </footer>
  </div>
</div>

<div class="minibar" aria-hidden="true">
  <div class="minibar-in">
    <span class="minibar-brand"><span class="mb-dot"></span>ACCA MA <em>Studyhub</em></span>
    <span class="minibar-stat"><b class="mb-count">0 / {total}</b><span class="mb-pct">0% done</span></span>
  </div>
  <span class="minibar-bar"><i></i></span>
</div>

<div class="progress"></div>
<button class="totop" aria-label="Back to top">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
    <path d="M12 19V5M6 11l6-6 6 6"/></svg>
</button>

<div id="views"></div>

<script id="site-data" type="application/json">@@SITE_DATA@@</script>
<script>{JS}</script>
</body>
</html>
'''

problems, notes = run_checks(chapters)
if problems or notes:
    print('checks: %d problem(s), %d note(s)%s'
          % (len(problems), len(notes),
             '' if '--check' in sys.argv else ' \u2014 run python3 build.py --check for details'))
else:
    print('checks: clean')

if '--check' in sys.argv:
    for line in problems:
        print('  problem:', line)
    for line in notes:
        print('  note:', line)
    print('check failed' if problems else 'check passed')
    sys.exit(1 if problems else 0)

# One source of truth: the browser build, the GitHub-pages style copy, the
# downloadable single file and the zip are all emitted from this one run.
OUT_HTML = 'index.html'
OUT_MIRROR = 'ACCA MA Studyhub Questions by MEOW.html'
OUT_ZIP = 'ACCA MA Studyhub Questions by MEOW.zip'
OUT_IMAGES = 'questions-images.json'
html_hosted = html_doc.replace('@@SITE_DATA@@', hosted_json)
html_inline = html_doc.replace('@@SITE_DATA@@', inline_json)
os.makedirs('site', exist_ok=True)
for path in (OUT_HTML, os.path.join('site', 'index.html')):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html_hosted)
with open(OUT_MIRROR, 'w', encoding='utf-8') as f:
    f.write(html_inline)
# the diagram payload sits next to both copies of the page (byte-identical data)
for path in (OUT_IMAGES, os.path.join('site', OUT_IMAGES)):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(images_json)
with zipfile.ZipFile(OUT_ZIP, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr(OUT_MIRROR, html_inline)

# social share image and tab icon live next to the deployed page
for src_name, out_name in (('og-cover.jpg', 'og-home.jpg'), ('favicon.png', 'favicon.png')):
    if not os.path.exists(src_name):
        continue
    with open(src_name, 'rb') as src:
        blob = src.read()
    # also drop the asset at the repo root, where static hosts such as Vercel
    # serve it as /og-home.jpg
    for dest in (os.path.join('site', out_name), out_name):
        with open(dest, 'wb') as dst:
            dst.write(blob)
print('written %s, site/index.html, %s, %s (%s MB)'
      % (OUT_HTML, OUT_MIRROR, OUT_ZIP,
         round(os.path.getsize(OUT_HTML) / 1e6, 2)))
