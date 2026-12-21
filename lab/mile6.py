"""python3 mile6.py SESSION propose-b|review-d12|decide

One proposal and a blind review. Preserve the verified incumbent on any
failure or tie. Never install model output. Desktop bars remain separate.
"""
import argparse
import json
from pathlib import Path
import shutil

import mile3
import mile4
import mile5
import mile_gate
import run
import witness
import workbench
import workguard

ORDER = ['propose-b', 'review-d12']
CHANGE = '''\nMiLE-6 addition: add desktop_evidence(row) in receipt.py. Keep summarize(row), its exact results and the existing CLI unchanged. Do not add CLI options. Reuse _get for nullable fields. Return None for d12. Otherwise return exactly:
  fps: aggregate.worst as supplied, or None if missing.
  late: list of 1-based request positions where read.chrome.late_pct > 1.1.
  missing: list of 1-based positions with absent/null lateness, including calls without a request.
  extra: list of 1-based positions of requests beyond the number of calls.
All lists in increasing order. Inspect all positions through max(call count, request count). Extra positions can also be late or missing. Never drop evidence because FPS already failed. Do not modify row or perform I/O.\n'''
EXAMPLE = '''
from receipt import desktop_evidence
row = dict(calls=[{}, {}], aggregate={'worst': 110}, requests=[dict(read=dict(chrome={'late_pct': 2}))])
assert desktop_evidence(row) == dict(fps=110, late=[1], missing=[2], extra=[])
assert desktop_evidence(dict(meta={'key':'d12'})) is None
print('desktop evidence checks passed')
'''
PROPOSE = '''Implement the MiLE-6 addition in CONTRACT. First read the entire workspace and run the public test, then write the complete updated receipt.py and retest. Report a single summary string explaining the change and actual tests.'''
REVIEW = '''Review the new desktop_evidence function in receipt.py against CONTRACT. You MUST read, then run the test, then finish. Do not write. Report one small concrete edge case for desktop_evidence, not summarize. Supply row, expected (the exact four-field desktop_evidence result for a local row), and finding (a string explaining your review and actual test result). Use a valid synthetic local row. Do not invent a defect if none is apparent.'''


def plan():
    paths = [Path(__file__), Path(mile5.__file__), Path(mile_gate.__file__)]
    return workbench.sha(mile5.plan() + mile_gate.BASE + ''.join(run.sha256(p) for p in paths))


def prepare(stage, folder, source):
    work = mile5.Handoff(stage, folder)
    shutil.copyfile(source, folder / work.target)
    for name, addition in [('CONTRACT', CHANGE), ('test.py', EXAMPLE)]:
        with (folder / name).open('a') as f:
            f.write(addition)
    return work


def decide(session):
    private = witness.directory(session)
    public = workguard.OUT / session
    baseline = private / 'incumbent.py'
    candidate = private / ORDER[0] / 'submission/receipt.py'
    result = dict(selected='baseline', selected_sha256=mile_gate.BASE)
    try:
        proposal, review = [json.loads((public / label / 'result.json').read_text()) for label in ORDER]
        digest = run.sha256(candidate)
        challenge = json.loads((private / ORDER[1] / 'report.json').read_text())
        if not (proposal['plan'] == review['plan'] == plan()
                and proposal['input_sha256'] == mile_gate.BASE
                and proposal['source_sha256'] == review['input_sha256'] == review['source_sha256'] == digest
                and review['report_sha256'] == run.sha256(private / ORDER[1] / 'report.json')):
            raise ValueError('evidence no longer matches handoff')
        ready = (proposal['state'] == review['state'] == 'passed'
                 and any(c.get('action') == 'test' and c.get('passed') is True for c in review['calls']))
        result = mile_gate.select(baseline, candidate, challenge, authorized=ready)
        result.update(candidate_sha256=digest, plan=proposal['plan'])
    except (OSError, ValueError, TypeError, KeyError) as error:
        result['error'] = type(error).__name__
    print(json.dumps(result, indent=1))
    if public.is_dir():
        workguard.save(public / 'decision.json', result)
    if 'error' in result:
        raise SystemExit('retained incumbent: incomplete or invalid evidence')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('session', type=witness.identifier)
    p.add_argument('label', choices=ORDER + ['decide'])
    args = p.parse_args()
    if args.label == 'decide':
        decide(args.session)
        return
    stage, arm = args.label.split('-')
    if stage == 'propose' and run.sha256(Path(__file__).with_name('mile_report.py')) != mile_gate.BASE:
        p.error('MiLE-6 requires the verified MiLE-5 incumbent')
    with mile3.cell(args, 'mile6', plan(), ORDER) as g:
        private = g.t.root.parent
        if stage == 'propose':
            source = private / 'incumbent.py'
            shutil.copyfile(Path(__file__).with_name('mile_report.py'), source)
            digest = mile_gate.BASE
            system, brief = mile3.SYSTEM, PROPOSE
        else:
            source = private / ORDER[0] / 'submission/receipt.py'
            prior = json.loads((g.results.parent / ORDER[0] / 'result.json').read_text())
            digest = prior['source_sha256']
            system, brief = mile5.REVIEW_SYSTEM, REVIEW
        folder = g.t.root / 'submission'
        work = prepare(stage, folder, source)
        target = folder / work.target
        g.data['input_sha256'] = run.sha256(target)
        if g.data['input_sha256'] != digest:
            raise ValueError('source changed before handoff')
        mile3.trial(g, work, arm, system, brief, mile4.FORMAT)
        g.data['source_sha256'] = run.sha256(target)
        report = g.t.root / 'report.json'
        if report.is_file():
            g.data['report_sha256'] = run.sha256(report)


if __name__ == '__main__':
    main()
