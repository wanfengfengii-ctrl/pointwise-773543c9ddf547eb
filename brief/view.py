from html import escape

from brief.archive import read_brief, seal_brief
from brief.evidence import EvidenceRejected, retire_conflict


def render_seal_form(lesson=''):
    return ('<h1>签存合讲单</h1><form method="post" action="/brief">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>甲席选题号 <input name="left" required></label>'
            '<label>乙席选题号 <input name="right" required></label><button>核验并签存</button></form>'
            '<form action="/brief/read"><label>合讲单号 <input name="number" type="number" min="1" required>'
            '</label><button>领回合讲单</button></form>')


def render_brief(archived):
    doc = archived.document
    entries = []
    for entry in doc.entries:
        seat = '甲席' if entry['seat'] == 'L' else '乙席'
        cues = ''.join(f'<li>{escape(cue)}</li>' for cue in entry['cues'])
        entries.append(f'<article data-seat="{entry["seat"]}" data-topic="{escape(entry["topic"])}" '
                       f'data-choice="{escape(entry["choice"])}" data-revision="{entry["revision"]}">'
                       f'<h2>{seat} · {escape(entry["topic"])} · {escape(entry["title"])}</h2>'
                       f'<p>选题号 {escape(entry["choice"])}，原稿修订 {entry["revision"]}</p><ol>{cues}</ol></article>')
    return (f'<section data-brief="{archived.number}"><h1>合讲单 {archived.number}</h1>'
            f'<p>课次 {escape(doc.lesson)}，冻结校对 {doc.review}</p>' + ''.join(entries)
            + f'<a href="/brief/read?number={archived.number}">复领本单</a></section>')


def submit_seal(archive, review, link, fetch_revision, form):
    if review is None:
        raise EvidenceRejected('课次尚无已生效初发')
    return 200, render_brief(seal_brief(archive, form['lesson'], review, link, fetch_revision,
                                       (form.get('left'), form.get('right')), guard=retire_conflict))


def read_brief_page(archive, number):
    archived = read_brief(archive, number)
    return (200, render_brief(archived)) if archived else (404, '<p>无此合讲单。</p>')
