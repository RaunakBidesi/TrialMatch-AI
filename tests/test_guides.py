"""plan1.1 S10: the role guides and the user-guide index."""
import re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ['GUIDE-COORDINATOR.md', 'GUIDE-INVESTIGATOR.md', 'GUIDE-ADMIN.md']
LINK = re.compile(r'!?\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)')


def links(path):
    return [m for m in LINK.findall(path.read_text(encoding='utf-8')) if not m.startswith(('http://', 'https://', 'mailto:'))]


@pytest.mark.parametrize('name', GUIDES)
def test_role_guide_structure(name):
    path = ROOT / 'docs' / 'guides' / name
    text = path.read_text(encoding='utf-8')
    images = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', text)
    assert len(images) >= 3 and all((path.parent / i).is_file() for i in images), images
    assert '\n## Sign in\n' in text and '\n## Only this role\n' in text
    assert re.search(r'`demo\.(crc|pi|admin)@trialmatch\.demo`', text) and 'password: see the project page' in text


@pytest.mark.parametrize('rel', ['docs/USER-GUIDE.md'] + [f'docs/guides/{g}' for g in GUIDES])
def test_links_resolve(rel):
    path = ROOT / rel
    for target in links(path):
        assert (path.parent / target).exists(), f'{rel}: {target}'


def test_user_guide_has_no_stale_text():
    text = (ROOT / 'docs/USER-GUIDE.md').read_text(encoding='utf-8')
    for stale in ('five fictional', 'Send for investigator review', 'MRN-0084', 'coordinators **cannot** set it', 'only **AML-204** has configured'):
        assert stale not in text, stale
    for g in GUIDES:
        assert f'guides/{g}' in text
