"""Build the defence Q&A guide: docs/答辩QA指南.md -> docs/答辩QA指南.pdf (A4, ReportLab).

Run from the repository root (Windows: uses the Microsoft YaHei fonts in C:/Windows/Fonts):
    pip install reportlab pypdf pypdfium2 pillow
    python docs/build_qa_pdf.py
Relative links in the Markdown become links to the GitHub repository. Also writes a page
montage to build/qa_review_montage.png and checks that all 32 questions are in the PDF.
"""
from pathlib import Path
from collections import Counter
from html import escape
import re
from urllib.parse import quote

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak, Table, TableStyle

root = Path(__file__).resolve().parents[1]
md = next((root / 'docs').glob('*QA*.md'))
out = md.with_suffix('.pdf')
for name, file in [('YH','msyh.ttc'),('YB','msyhbd.ttc')]:
    pdfmetrics.registerFont(TTFont(name,'C:/Windows/Fonts/'+file,subfontIndex=0))
pdfmetrics.registerFontFamily('YH',normal='YH',bold='YB',italic='YH',boldItalic='YB')
ink,teal,light,slate = '#1b313a','#106c67','#deeeeb','#435d69'
def sty(name, size, leading, color=ink, **kwargs):
    return ParagraphStyle(name,fontName='YH',fontSize=size,leading=leading,
                          textColor=colors.HexColor(color),wordWrap='CJK',**kwargs)
body=sty('text',10.1,16.7,spaceAfter=8)
compact=sty('compact',9.35,14.6,spaceAfter=5)
source=sty('source',8.8,14,teal,spaceAfter=7)
title=sty('title',25,34,teal,spaceAfter=5)
h2=sty('part',16.2,24,teal,spaceAfter=11)
h3=sty('topic',13.1,20,'#104a48',spaceBefore=5,spaceAfter=7)
question=sty('q',12.2,17.3,teal,spaceBefore=5,spaceAfter=5)
answer=ParagraphStyle('answer',fontName='YH',fontSize=9.8,leading=14.6,
                      textColor=colors.HexColor('#24454f'),leftIndent=9,borderPadding=5,
                      backColor=colors.HexColor('#eff6f4'),spaceBefore=1,spaceAfter=10)
desc=sty('desc',9.7,15.8,spaceAfter=6)
cell=sty('cell',8.9,14)
badge=sty('label',9.4,15,slate,spaceAfter=9)
story=[]
def link(m):
    label, tgt = m.groups()
    if not tgt.startswith(('http:', 'https:')):
        path = (md.parent/tgt).resolve()
        assert path.exists(), path
        kind='tree' if path.is_dir() else 'blob'
        tgt = 'https://github.com/miemiess/EMG-Insight/'+kind+'/main/'+quote(path.relative_to(root).as_posix())
    return '<a color="'+teal+'" href="'+escape(tgt,quote=True)+'">'+escape(label)+'</a>'
def mark(s):
    vals=[]
    def capture(m):
        vals.append(link(m))
        return 'LINKTOKEN'+str(len(vals)-1)+'END'
    s=re.sub(r'\[([^]]+)\]\(([^)]+)\)',capture,s)
    s=escape(s)
    s=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',s)
    s=re.sub(r'`([^`]+)`', r'<font color="#2c5964">\1</font>',s)
    for i,v in enumerate(vals):
        s=s.replace('LINKTOKEN'+str(i)+'END',v)
    return s
def para(s,style):
    return Paragraph(mark(s),style)
def make_table(rows):
    data=[[para(('**'+col+'**' if i==0 else col),cell) for col in row] for i,row in enumerate(rows)]
    tab=Table(data,colWidths=[62,319,105],repeatRows=1,hAlign='LEFT',spaceAfter=9)
    tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(light)),
                             ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f8f7')]),
                             ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),
                             ('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
    return tab
class Guide(SimpleDocTemplate):
    def afterFlowable(self,f):
        if not hasattr(f,'style') or f.style.name not in ('part','topic','q'):
            return
        title=f.getPlainText()
        if f.style.name=='q' and not re.match(r'Q(01|06|11|16|21|27)',title):
            return
        key='topic'+str(self.seq.nextf('outline'))
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(title,key,level=0 if f.style.name=='part' else 1,closed=False)
def decor(c,doc):
    w,h=A4
    c.saveState()
    c.setStrokeColor(colors.HexColor('#b8d4cf'))
    c.line(19*mm,h-18*mm,w-19*mm,h-18*mm)
    c.setFont('YH',8.5);c.setFillColor(colors.HexColor(teal))
    c.drawString(19*mm,h-15*mm,'EMGInsight   /   第 12 组')
    c.drawRightString(w-19*mm,h-15*mm,'PML   ·   项目答辩指南')
    c.line(19*mm,16*mm,w-19*mm,16*mm)
    c.setFont('YH',8);c.setFillColor(colors.HexColor(slate))
    c.drawString(19*mm,11*mm,'2026.12   /   项目证据与英文问答')
    c.drawRightString(w-19*mm,11*mm,str(doc.page))
    c.restoreState()
lines=md.read_text(encoding='utf-8').splitlines()
idx=0
qa=False
intro=True
while idx<len(lines):
    line=lines[idx].strip();idx+=1
    if not line:continue
    if line.startswith('|'):
        rows=[line]
        while idx<len(lines) and lines[idx].startswith('|'):
            rows.append(lines[idx]);idx+=1
        story.append(make_table([[c.strip() for c in row.strip('|').split('|')] for j,row in enumerate(rows) if j!=1]))
    elif line.startswith('# '): story.append(para('**'+line[2:]+'**',title))
    elif line.startswith('## '):
        if not line.startswith('## 第一'):story.append(PageBreak())
        qa=line.startswith('## 第二')
        story.append(para('**'+line[3:]+'**',h2))
    elif line.startswith('### '):
        t=line[4:]
        if t.startswith('5　'):intro=False
        if re.match(r'(3　|5　|6　|7　|8　|Q06|Q11|Q16|Q21|Q27)',t):
            story.append(PageBreak())
        story.append(para('**'+t+'**',question if qa else h3))
    elif line.startswith('**English**'):
        story.append(para(line.replace('**English**　','',1),answer))
    else:
        st=source if line.startswith('资料：') else badge if line.startswith('第 12 组') else desc if qa else compact if intro else body
        story.append(para(line,st))
doc=Guide(str(out),pagesize=A4,leftMargin=18*mm,rightMargin=18*mm,
          topMargin=22*mm,bottomMargin=19*mm,title='EMGInsight 项目答辩指南',author='EMGInsight · 第 12 组')
doc.build(story,onFirstPage=decor,onLaterPages=decor)
import pypdfium2 as pdfium
from pypdf import PdfReader
from PIL import Image,ImageOps,ImageDraw
pdf=pdfium.PdfDocument(str(out))
mosaic=Image.new('RGB',(4*195,((len(pdf)+3)//4)*294),'#cbd3d2')
draw=ImageDraw.Draw(mosaic)
for i,page in enumerate(pdf):
    pic=page.render(scale=.75).to_pil().convert('RGB')
    pic.thumbnail((187,268))
    x,y=i%4*195+4,i//4*294+5
    mosaic.paste(pic,(x,y));draw.text((x+6,y+268),str(i+1),fill='#172b2a')
    txt=page.get_textpage().get_text_range()
    print(i+1,len(txt),txt[34:89].replace('\r',' ').replace('\n',' '))
(root/'build').mkdir(exist_ok=True)
mosaic.save(root/'build'/'qa_review_montage.png')
reader=PdfReader(out)
alltext=''.join(p.extract_text() for p in reader.pages)
for i in range(1,33):
    assert len(re.findall(r'Q%02d\s'%i,alltext))>=1,f'missing Q{i}'
print('pages:',len(pdf),'links:',sum(len(p.get('/Annots',[])) for p in reader.pages),'bytes:',out.stat().st_size)
