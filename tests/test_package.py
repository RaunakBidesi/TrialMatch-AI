from pathlib import Path
from html.parser import HTMLParser
import json
ROOT=Path(__file__).resolve().parents[1]
class Parser(HTMLParser):
    def __init__(self):super().__init__();self.ids=[];self.events=[]
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k=='id':self.ids.append(v)
            if k.startswith('on'):self.events.append(k)
def test_html_identifiers_and_no_inline_execution():
    p=Parser();p.feed((ROOT/'app/index.html').read_text(encoding='utf-8'))
    assert len(p.ids)==len(set(p.ids));assert not p.events
    assert 'id="systemStatus"' in (ROOT/'app/index.html').read_text(encoding='utf-8')
def test_no_seeded_patients_or_trials():
    # plan1.1 S1: the 5 seeded demo patients duplicated dataset patients 90007-90011; patients/trials now come only from the dataset
    assert not (ROOT/'app/seed.json').exists()
    for f in ['app/store.py','app/main.py','app/app.js','scripts/launch.py']:
        text=(ROOT/f).read_text(encoding='utf-8')
        assert 'seed.json' not in text and 'MRN-00842' not in text
def test_files_and_configuration():
    for path in ['start.sh','start.bat','Start-TrialMatch.command','scripts/start_mac_linux.sh','scripts/start_windows.bat','scripts/launch.py','scripts/share_demo.sh','supabase/schema.sql','.env.example','docs/guides/INSTALL-MAC.md']:
        assert (ROOT/path).is_file()
    assert 'DATABASE_MODE=supabase' in (ROOT/'.env.example').read_text(encoding='utf-8')
    assert 'curl' not in (ROOT/'scripts/start_mac_linux.sh').read_text(encoding='utf-8')
    assert "app.mount" not in (ROOT/'app/main.py').read_text(encoding='utf-8')
