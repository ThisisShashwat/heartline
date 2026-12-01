"""The style block of the HTML report (backlog T071): light, dark and print, with no font, image
or address from outside the file.

The colours are the reference palette of the data-visualisation guidance: two series (blue and
orange, checked for colour-blind separation and 3:1 contrast against each surface in both modes) and
a one-hue blue ramp for the grid, lightest for the least time in light mode and darkest in dark
mode, where the ramp is stepped for the dark surface and not flipped. Text is always in the primary
or the secondary ink, never in a series colour.

Blue and orange are told apart by colour only, which is lost on a grey print and under forced
colours (the browser paints every fill in one system colour). There the second series, the time an
engine loses, is an outline and the first stays solid, so the two differ by shape (T071a). It is a
style rule and not a hatch pattern, because a `url(#pattern)` in the style block would need the
page's no-`url(` test loosened, and an outline does not depend on which colours the printer or the
browser keeps.
"""

CSS = """
:root{color-scheme:light dark;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;
--line:#e1e0d9;--axis:#c3c2b7;--track:#efeeea;--link:#1c5cab;--s1:#2a78d6;--s2:#eb6834;
--h1:#cde2fb;--h2:#86b6ef;--h3:#3987e5;--h4:#1c5cab;--h5:#0d366b}
@media (prefers-color-scheme:dark){:root{--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;
--ink2:#c3c2b7;--line:#2c2c2a;--axis:#383835;--track:#232321;--link:#86b6ef;--s1:#3987e5;
--s2:#d95926;--h1:#0d366b;--h2:#184f95;--h3:#2a78d6;--h4:#6da7ec;--h5:#b7d3f6}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.page{max-width:62rem;margin:0 auto;padding:16px}
h1{font-size:1.6rem;line-height:1.2;margin:.5rem 0 1rem;overflow-wrap:anywhere}
h2{font-size:1.25rem;line-height:1.3;margin:2.5rem 0 .75rem;padding-top:1rem;
border-top:1px solid var(--line)}
p,li{max-width:46rem;overflow-wrap:anywhere}
a{color:var(--link)}
:focus-visible{outline:3px solid var(--s1);outline-offset:2px}
.skip{position:absolute;left:-999px;top:0;padding:.5rem 1rem;background:var(--ink);
color:var(--page)}
.skip:focus{left:16px;top:8px;z-index:1}
.banner{border-left:4px solid var(--s2);background:var(--surface);padding:.75rem 1rem;margin:1rem 0}
.summary{font-size:1.1rem}
nav ul{list-style:none;display:flex;flex-wrap:wrap;gap:.25rem 1rem;padding:0;margin:1rem 0}
.sub{margin:1.5rem 0 0}
.group>.sub-title{font-size:1.1rem}
.sub-title{margin:0 0 .25rem}
.scroll{overflow-x:auto;max-width:100%;margin:.5rem 0 1rem}
table{border-collapse:collapse;font-size:.9rem;font-variant-numeric:tabular-nums}
caption{text-align:left;color:var(--ink2);font-size:.85rem;padding:.25rem 0}
th,td{border-bottom:1px solid var(--line);padding:.3rem .6rem;text-align:left;vertical-align:top}
th{border-bottom:2px solid var(--axis);font-weight:600;white-space:nowrap}
td{overflow-wrap:anywhere}
#subjects td:first-child{min-width:11rem}
.num{text-align:right}
figure{margin:1rem 0}
figcaption{color:var(--ink2);font-size:.85rem;margin-top:.25rem}
.figure{display:block;width:100%;max-width:30rem;height:auto}
.lab{fill:var(--ink2);font:11px system-ui,-apple-system,"Segoe UI",sans-serif}
.name{fill:var(--ink);font-weight:600}
.s1{fill:var(--s1)}.s2{fill:var(--s2)}.track{fill:var(--track)}
.h1{fill:var(--h1)}.h2{fill:var(--h2)}.h3{fill:var(--h3)}.h4{fill:var(--h4)}.h5{fill:var(--h5)}
.axis{stroke:var(--axis);stroke-width:1;fill:none}
details{margin:.5rem 0}
summary{cursor:pointer;color:var(--link)}
code{font:.9em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--surface);
padding:0 .25em;border-radius:3px}
@media print{
:root{--page:#fff;--surface:#fff;--ink:#000;--ink2:#333;--line:#ccc;--axis:#999;--track:#eee;
--link:#000;--s1:#2a78d6;--s2:#eb6834;--h1:#cde2fb;--h2:#86b6ef;--h3:#3987e5;--h4:#1c5cab;
--h5:#0d366b}
.skip,nav{display:none}
body{font-size:11pt}
h2{break-after:avoid}
table,figure,.sub{break-inside:avoid}
.group{break-inside:auto}
.scroll{overflow:visible}
}
@media print,(forced-colors:active){
.s2{fill:none;stroke:var(--ink);stroke-width:1.5}
}
"""
