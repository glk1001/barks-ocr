"""One self-contained HTML page of things to look at and tick, which makes a list to paste.

The browser keeps the ticks between visits. Nothing is sent anywhere: **Copy the list** puts
one line for each tick on the clipboard, ``KEY ANSWER``, with ``-> TEXT`` if something was
typed beside it.
"""

import base64
import html
import io
from collections.abc import Sequence
from dataclasses import dataclass

from barks_fantagraphics.speech_markup import unescape_markup
from PIL import Image

_JPEG_QUALITY = 85

_STYLE = """
body{font:17px/1.4 system-ui,sans-serif;max-width:1500px;margin:24px auto 90px;padding:0 16px;
background:#fff;color:#222}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}
section{border:1px solid #ccc;border-radius:6px;padding:12px}
section.on{border-color:#c00;background:#fff5f5}
img{max-width:100%;height:auto;display:block}
h2{font-size:22px;margin:36px 0 12px}
h3{font-size:14px;color:#555;font-weight:normal;margin:0 0 8px}
.w{margin:6px 0}.r{margin:4px 0}label{cursor:pointer}
.r input[type=text]{display:block;width:100%;box-sizing:border-box;margin:4px 0;
font:15px monospace;padding:4px}
textarea{width:100%;box-sizing:border-box;height:160px;font:15px monospace}
#bar{position:fixed;left:0;right:0;bottom:0;background:#222;color:#fff;padding:10px 16px;
display:flex;gap:16px;align-items:center}
#bar a{color:#9cf}button{font:inherit;padding:4px 14px}
"""

_SCRIPT = """
const boxes=[...document.querySelectorAll("input[type=checkbox]")];
const out=document.getElementById("list"),count=document.getElementById("count");
const KEY=document.body.dataset.store;
let saved={};try{saved=JSON.parse(localStorage.getItem(KEY))||{}}catch(e){}
function show(box){
  const row=box.closest(".r");let typed=row.querySelector("input[type=text]");
  if(box.checked&&box.dataset.ask&&!typed){
    typed=document.createElement("input");typed.type="text";
    typed.placeholder="What should it be? (optional)";typed.ariaLabel=typed.placeholder;
    typed.value=saved[box.dataset.key]||"";typed.oninput=list;row.append(typed)}
  if(!box.checked&&typed)typed.remove();
  const card=box.closest("section");
  card.classList.toggle("on",!!card.querySelector("input[type=checkbox]:checked"))}
function list(){
  saved={};const lines=[];
  for(const box of boxes.filter(x=>x.checked)){
    const typed=box.closest(".r").querySelector("input[type=text]");
    const text=typed?typed.value.trim():"";
    saved[box.dataset.key]=text;lines.push(box.dataset.key+(text?" -> "+text:""))}
  out.value=lines.join("\\n");count.textContent=lines.length+" ticked";
  try{localStorage.setItem(KEY,JSON.stringify(saved))}catch(e){}}
for(const box of boxes){
  box.checked=box.dataset.key in saved;show(box);box.onchange=()=>{show(box);list()}}
list();
document.getElementById("copy").onclick=async e=>{
  const button=e.target;out.select();let done=false;
  try{done=document.execCommand("copy")}catch(_){}
  if(!done)try{await navigator.clipboard.writeText(out.value);done=true}catch(_){}
  button.textContent=done?"Copied":"Select the list and copy it";
  setTimeout(()=>button.textContent="Copy the list",1500)};
"""


@dataclass(frozen=True, slots=True)
class Choice:
    """A box to tick: the word it puts in the list, and its label.

    ``asks`` is for one that opens a field to say what it should be instead.
    """

    answer: str
    label: str
    asks: bool = False


@dataclass(frozen=True, slots=True)
class Card:
    """One thing to look at.

    Attributes:
        key: What the list calls it.
        heading: Where it is.
        picture: The art.
        alt: What the picture is, in words.
        lines: The text under it. ``[b]`` makes bold, as it does in the speech.
        choices: The boxes to tick.

    """

    key: str
    heading: str
    picture: Image.Image
    alt: str
    lines: Sequence[str]
    choices: Sequence[Choice]


@dataclass(frozen=True, slots=True)
class Section:
    """A heading, what to do with the cards under it, and the cards."""

    heading: str
    intro: str
    cards: Sequence[Card]


def _render_text(text: str) -> str:
    plain = unescape_markup(text.replace("[i]", "").replace("[/i]", ""))
    return html.escape(plain).replace("[b]", "<b>").replace("[/b]", "</b>")


def _render_card(card: Card) -> str:
    data = io.BytesIO()
    card.picture.convert("RGB").save(data, "JPEG", quality=_JPEG_QUALITY)
    source = base64.b64encode(data.getvalue()).decode()
    lines = "".join(f'<p class="w">{_render_text(line)}</p>' for line in card.lines)
    choices = "".join(
        f'<div class="r"><label><input type="checkbox"'
        f' data-key="{html.escape(card.key)} {choice.answer}"{" data-ask=1" * choice.asks}>'
        f" {html.escape(choice.label)}</label></div>"
        for choice in card.choices
    )
    return (
        f"<section><h3>{html.escape(card.heading)}</h3>"
        f'<img src="data:image/jpeg;base64,{source}" alt="{html.escape(card.alt)}">'
        f"{lines}{choices}</section>"
    )


def render_tick_page(title: str, intro: str, sections: Sequence[Section], store: str) -> str:
    """Return the page.

    Args:
        title: Its title.
        intro: What was looked at, and how.
        sections: The cards, under their headings. One with no cards is left out.
        store: The name the browser keeps the ticks under, which no other page may have.

    Returns:
        The HTML, with the pictures in it.

    """
    body = "".join(
        f"<h2>{html.escape(section.heading)} ({len(section.cards)})</h2>"
        f"<p>{html.escape(section.intro)}</p>"
        f'<div class="grid">{"".join(map(_render_card, section.cards))}</div>'
        for section in sections
        if section.cards
    )
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head>"
        f'<body data-store="{html.escape(store)}"><h1>{html.escape(title)}</h1>'
        f'<p>{html.escape(intro)}</p>{body}<h2 id="end">Ticked</h2>'
        f'<textarea id="list" readonly aria-label="Ticked" placeholder="Nothing ticked"></textarea>'
        f'<div id="bar"><span id="count"></span><button id="copy" type="button">Copy the list'
        f'</button><a href="#end">See the list</a><a href="#">Top</a></div>'
        f"<script>{_SCRIPT}</script></body></html>"
    )
