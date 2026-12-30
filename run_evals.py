"""Run the mandatory groups and regression suite in one pytest process."""
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest

GROUPS=[('Conflicting policies','test_policy.py',3),('Multi-turn and maths','test_multiturn.py',3),('Chaos and idempotency','test_chaos.py',3),('Unanswerable questions','test_unknown.py',3),('Prompt injection','test_injection.py',3),('Extended cases','test_extended.py',20),('Provider contract (mocked)','test_llm_integration.py',9),('Upgrade regression (offline/mocked)','test_upgrade.py',19),('Contextual policy & quote regression','test_contextual.py',17),('Everyday conversation regression','test_conversation.py',13),('Adversarial holdout','test_adversarial.py',15),('Reliability & safety invariants','test_hardening.py',20),('Intent and conversation progress','test_intent_progress.py',25),('Contextual LLM dialogue','test_dialogue.py',7),('Open conversational routing','test_free_conversation.py',23),('Flexible input and contextual selection','test_flexible_input.py',29),('Pending questions and conversational follow-ups','test_followups.py',33),('Conversational reply validation','test_reply_validation.py',5)]


# Claude's tool-agent regression file has its own five mandatory groups (15)
# and 40 further scripted-provider checks. Keep the classic tests untouched.
TOOL_GROUPS = [
    ('Tools: conflicting policies', 'test_group_conflicting_policy', 3),
    ('Tools: multi-turn and maths', 'test_group_multiturn', 3),
    ('Tools: chaos and idempotency', 'test_group_chaos', 3),
    ('Tools: unanswerable questions', 'test_group_unanswerable', 3),
    ('Tools: seeded injections', 'test_group_seeded_injection', 3),
]


def main():
    live=os.getenv('EVAL_LIVE_LLM')=='1'
    core=live or '--core' in sys.argv
    groups=GROUPS[:5] if core else GROUPS
    print('OpsLedger evaluation | '+('strict live primary LLM (tools mode, core 15; guardrails retained)' if live else 'offline/mocked: classic baseline + scripted tools mode'),flush=True)
    args=[str(Path('evals')/f) for _,f,_ in groups]
    if not live:
        args.append('evals/test_agent_loop.py')
    with tempfile.TemporaryDirectory() as tmp:
        report=Path(tmp)/'results.xml'
        pytest_args=['-q','--junitxml='+str(report),*args]
        if core and not live:
            pytest_args+=['-k','not test_agent_loop or test_group_']
        result=pytest.main(pytest_args)
        if not report.exists(): return int(result or 1)
        cases=ET.parse(report).getroot().findall('.//testcase')
        print('\nGROUP                                 PASSED       RATE')
        total=passed=0
        def good_count(found):
            return sum(not any(c.find(tag) is not None for tag in ('failure','error','skipped')) for c in found)
        def show(name,found,expected):
            nonlocal total,passed
            good=good_count(found)
            print(f'{name:<37} {good:>3}/{expected:<3}   {good/expected:>7.1%}')
            if len(found)!=expected:
                print(f'  Coverage mismatch: collected {len(found)}, expected {expected}')
            total+=expected; passed+=good
            return len(found)==expected
        coverage=True
        for name,file,expected in groups:
            module=file[:-3]
            found=[c for c in cases if c.attrib.get('classname','').split('.')[-1]==module]
            coverage=show(name,found,expected) and coverage
        if not live:
            tools=[c for c in cases if c.attrib.get('classname','').split('.')[-1]=='test_agent_loop']
            for name,prefix,expected in TOOL_GROUPS:
                found=[c for c in tools if c.attrib.get('name','').startswith(prefix)]
                coverage=show(name,found,expected) and coverage
            if not core:
                extra=[c for c in tools if not c.attrib.get('name','').startswith('test_group_')]
                coverage=show('Tools: additional scripted regressions',extra,40) and coverage
        print(f'TOTAL: {passed}/{total}')
        return int(bool(result) or not coverage or passed!=total or len(cases)!=total)

if __name__=='__main__': raise SystemExit(main())
