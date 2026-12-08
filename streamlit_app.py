import re
from datetime import date
from io import BytesIO

MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
DATE = r'(?:\d{1,2}[ ./-]+(?:\d{1,2}|[A-Za-z]{3,9})[ ./-]+\d{2,4}|\d{8})'
NUM = r'[\d.,]+'
UNIT = r'PCS?|EA|UNT|CV|CARTON|KARTON|CAR|BOX|PACK|INNER|UNIT|SET|KG'

def parse_date(value):
    parts = re.findall(r'[A-Za-z]+|\d+', str(value))
    if len(parts) == 1 and len(parts[0]) == 8:
        y,m,d = parts[0][:4], parts[0][4:6], parts[0][6:]
    elif len(parts) == 3:
        d,m,y = parts
        if len(d) == 4:
            y,m,d = parts
    else:
        return ''
    m = {'agu':'aug','okt':'oct','des':'dec','mei':'may'}.get(m.lower()[:3],m.lower()[:3])
    try:
        return date(int(y)+(2000 if len(y)==2 else 0), int(m) if m.isdigit() else MONTHS.index(m)+1,int(d)).isoformat()
    except ValueError:
        return ''

def quantity(value):
    v = str(value)
    if re.fullmatch(r'\d{1,3}(?:,\d{3})+', v):
        return float(v.replace(',',''))
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', v):
        return float(v.replace('.',''))
    return float(v.replace('.','').replace(',','.') if ',' in v else v)

def parse(text, filename):
    def pick(regex):
        m = re.search(regex,text,re.I|re.M)
        return m[1].strip() if m else ''
    number = pick(r'(?:Purchase Number|PO Number|PO NO\.?|FPP Number|Nomor F P P)\s*[:+]?\s*([A-Z0-9][A-Z0-9/-]{3,})')
    number = number or pick(r'^\s*(?:No\s*:|#)\s*((?:450\s+\d+)|[A-Z0-9][A-Z0-9/-]{4,})')
    number = number or filename.split(' Delivery')[0].split(' delivery')[0]
    requested = pick(r'(?:Requested Delivery Date|Estimated Delivery At|Delivery Date|Tanggal Kirim|Required Date|Date Required|Shipping Date)\s*[:;]?\s*('+DATE+r')')
    file_date = re.search(r'delivery\s+[\w]+,\s*('+DATE+r')',filename,re.I)
    file_date = parse_date(file_date[1]) if file_date else ''
    delivery = parse_date(requested)
    destination = pick(r'DELIVER TO:\s*\([^)]+\)\s*([^\n]+)') or pick(r'Delivery To[ \t]{2,}([^\n]+)') or pick(r'Warehouse\s*:\s*([^\n]+)') or pick(r'Harap dikirim ke\s*:\s*\n\s*([^\n]+)') or pick(r'following details to\s+([^\n]+?)\s{2,}Hour')
    customer = pick(r'Billing Name[ \t]*:[ \t]*([^\n]+)')
    branches = [('LAWSON','Lawson'),('PT MIDI UTAMA','Alfamidi'),('Mitra Buana Sakti','Maxx Coffee'),('Filosofi Literasi','Filosofi Literasi'),('Citarasa Prima','Citarasa Prima'),('ARAH Coffee','ARAH Coffee'),('Toast Box','Toast Box'),('PIZZA MARZANO|PM Bintaro','Pizza Marzano'),('Astro Technologies','Astro'),('Padang Golf Cikarang','Jababeka Golf'),('KAWANA','Kawana Golf')]
    customer = customer or next((name for token,name in branches if re.search(token,text+' '+filename,re.I)), '')
    rows = []
    def add(product, qty, unit, sku='', day='', outlet='', pack=None):
        label = re.sub(r'\s*//\s*Pcs$', '', product.strip(' |'), flags=re.I)
        if not label:
            return
        packaging = re.search(r'(?:1\s*(?:UNT|CV|BOX|PACK|CAR)\s*[=x]\s*)(\d+)\s*(?:EA|PCS)', label,re.I)
        unit = unit.upper()
        if unit == 'CAR' and not packaging:
            packaging = re.search(r'\b1\s*x\s*(\d+)\s*$',label,re.I)
        pieces = 1 if unit in ('PC','PCS','EA') else pack or (int(packaging[1]) if packaging else None)
        day = parse_date(day) if day else delivery
        rows.append(dict(Customer=customer, PO=number, Tujuan=outlet or destination,
                     Tanggal_PO=day, Tanggal_Nama_File=file_date, Kirim_Final='', SKU=sku,
                     Produk=label, Qty=quantity(qty), Satuan=unit, Pcs_per_Satuan=pieces,
                     Pilih=not bool(re.search(r'\bOPEX\b|\bBIAYA KIRIM\b',label,re.I))))
    lines = text.splitlines()
    for i,line in enumerate(lines):
        if customer in ('Lawson','Alfamidi'):
            m = re.match(r'^\s*#?\s*\d+\s*(\D.*?)\s+\d+\s*B,\s*\d+\s*H\s+(\d+)\s+(\d+)\b',line,re.I)
            if m and i+1<len(lines):
                columns = lines[i+1].replace('(cid:9)',' ').split()
                if customer=='Lawson' and len(columns)>=3 and re.fullmatch(r'\d{7,}',columns[0]):
                    columns.pop(0)
                if len(columns)>=3:
                    for value,unit,pack in [(columns[0],'CARTON',int(m[3])),(columns[1],'PCS',1)]:
                        if re.fullmatch(NUM,value) and quantity(value)>0:
                            add(m[1],value,unit,m[2],pack=pack)
            continue
        if customer in ('Jababeka Golf','Kawana Golf'):
            # OCR can move the price ahead of the unit. Review these scans manually.
            continue
        m = re.match(r'^\s*\d+\s+(\w+)\s+('+DATE+r')\s+(.+?)\s+('+NUM+r')\s+('+UNIT+r')\s+(?:[\d.,]+\s+){1,2}[\d.,]+\s*$',line,re.I)
        if m:
            if customer=='Maxx Coffee':
                add(m[3],m[4],m[5],day=m[2],outlet=m[1])
            else:
                add(m[3],m[4],m[5],m[1],m[2])
            continue
        m = re.match(r'^\s*\d+\s+(\d{5,})\s+(.+?)\s+('+NUM+r')\s+('+UNIT+r')\s+Rp',line,re.I)
        if m:
            add(m[2],m[3],m[4],m[1])
            continue
        m = re.match(r'^\s*\d+\s+(.+?)\s+('+UNIT+r')\s+('+NUM+r')\s+(?=\d)',line,re.I)
        if m:
            add(m[1],m[3],m[2])
            continue
        m = re.match(r'^\s*\d+\s+(.+?)\s+('+NUM+r')\s+('+UNIT+r')\s+(?:Rp|\d)',line,re.I)
        if m:
            add(m[1],m[2],m[3])
            continue
        if customer=='Astro':
            m = re.match(r'^\s*(\d{5,})\s+\[1\s+(Pack|Box|Inner)\s*[xX]\s*(\d+)\s+Pcs\]\s*(.+?)\s+(\d+)\s+Rp',line,re.I)
            if m:
                continuation = lines[i+1].strip().split() if i+1<len(lines) else []
                product = m[4] + (' Bakery' if continuation and continuation[0]=='Bakery' else '')
                add(product,m[5],m[2],m[1],pack=int(m[3]))
    if not rows:
        rows.append(dict(Customer=customer,PO=number,Tujuan=destination,Tanggal_PO=delivery,Tanggal_Nama_File=file_date,Kirim_Final='',SKU='',Produk='',Qty=None,Satuan='',Pcs_per_Satuan=None,Pilih=True))
    return rows

def extract(upload):
    import pymupdf
    from docx import Document
    name = upload.name.lower()
    if name.endswith('.docx'):
        document = Document(BytesIO(upload.getvalue()))
        chunks = []
        for table in document.tables:
            for row in table.rows:
                chunks.append('  '.join(cell.text.strip() for cell in row.cells))
        text = '\n'.join(chunks)
        result = parse(text,upload.name)
        template = result[0]
        items = []
        for table in document.tables:
            for index,row in enumerate(table.rows):
                labels = [cell.text.strip().lower() for cell in row.cells]
                if 'products' not in labels:
                    continue
                qty_col = next((x for x,label in enumerate(labels) if label in ('qty','qty (box)','qty box')),None)
                if qty_col is None: continue
                for item in table.rows[index+1:]:
                    values = [cell.text.strip() for cell in item.cells]
                    product = values[labels.index('products')]
                    qty = values[qty_col]
                    if product and re.fullmatch(NUM,qty):
                        unit = values[labels.index('unit of measure')] if 'unit of measure' in labels else 'BOX'
                        pos = next((x for x,label in enumerate(labels) if label in ('pcs / box','pcs/box','pcs per box','isi per box')),None)
                        pack = int(values[pos]) if pos is not None and values[pos].isdigit() else None
                        items.append(dict(template,Produk=product,Qty=quantity(qty),Satuan=unit.upper(),Pcs_per_Satuan=pack or (1 if unit.lower() in ('pc','pcs') else None)))
                break
        return items or result,text,False,[]
    import subprocess
    import shutil
    from tempfile import TemporaryDirectory
    warnings = []
    with pymupdf.open(stream=upload.getvalue()) as doc, TemporaryDirectory() as temporary:
        texts, used_ocr = [], False
        for i,page in enumerate(doc):
            # Preserve the spacing between columns.
            import io
            import pdfplumber
            if i == 0:
                layout = pdfplumber.open(io.BytesIO(upload.getvalue()))
            txt = layout.pages[i].extract_text(layout=True) or ''
            if not txt.strip():
                used_ocr = True
                if shutil.which('tesseract'):
                    path = temporary+'/scan.png'
                    page.get_pixmap(dpi=220).save(path)
                    proc = subprocess.run(['tesseract',path,'stdout','--psm','6'],capture_output=True,text=True,timeout=90)
                    txt = proc.stdout
                    if proc.returncode: warnings.append(f'OCR halaman {i+1} gagal.')
                else:
                    warnings.append(f'Halaman {i+1} membutuhkan Tesseract OCR.')
            texts.append(txt)
        layout.close()
    text = '\n'.join(texts)
    return parse(text,upload.name),text,used_ocr,warnings


from datetime import timedelta
from io import BytesIO
import hashlib
import json


import pandas as pd
import streamlit as st




FIELDS = ['Pilih','Customer','PO','Tujuan','Tanggal_PO','Tanggal_Nama_File','Kirim_Final',
          'SKU','Produk','Qty','Satuan','Pcs_per_Satuan','File']
LABELS = {'Tanggal_PO':'Tanggal kirim di PO','Tanggal_Nama_File':'Tanggal di nama file',
          'Kirim_Final':'Kirim final (DD/MM/YYYY)','Pcs_per_Satuan':'Pcs per satuan'}



def frame(rows):
    df = pd.DataFrame(rows,columns=FIELDS)
    def read_number(value):
        if value is None:
            return None
        try:
            return quantity(value.strip()) if isinstance(value,str) else float(value)
        except ValueError:
            return None
    for col in ['Qty','Pcs_per_Satuan']:
        df[col] = pd.to_numeric(df[col].map(read_number),errors='coerce')
    return df


def read_input(name, data):
    class Upload:
        def getvalue(self):
            return data
    upload = Upload()
    upload.name = name
    if name.lower().endswith(('.csv','.xlsx')):
        source = pd.read_csv(BytesIO(data),dtype=str,keep_default_na=False) if name.lower().endswith('.csv') else pd.read_excel(BytesIO(data),dtype=str,keep_default_na=False)
        return [],'',False,[],source
    rows,raw,ocr,warnings = extract(upload)
    return rows,raw,ocr,warnings,None

def date_display(value):
    return '/'.join(str(value).split('-')[::-1]) if value else ''

def safe_for_excel(df):
    return df.map(lambda v: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v)

def export(detail, tables):
    output = BytesIO()
    with pd.ExcelWriter(output,engine='openpyxl') as writer:
        safe_for_excel(detail.rename(columns=LABELS)).to_excel(writer,sheet_name='INPUT PO',index=False)
        for i,(title,table) in enumerate(tables,1):
            name = f'Produksi {i}'
            safe_for_excel(table).to_excel(writer,sheet_name=name,index=False,startrow=1)
            writer.sheets[name]['A1'] = title
            writer.sheets[name].freeze_panes='D3'
    return output.getvalue()

st.set_page_config(page_title='Scanner PO · Demo',layout='wide')
st.title('Scanner PO · Demo')
st.info('Demo publik. Gunakan berkas dummy.')
st.caption('Baca PO, cek item dan tanggal, lalu buat rekap mingguan produksi.')
uploads = st.file_uploader('Pilih PO',type=['pdf','docx','xlsx','csv'],accept_multiple_files=True,max_upload_size=12)
if not uploads:
    st.stop()

rows = []
seen = set()
hashes = []
for i,file in enumerate(uploads):
    data = file.getvalue()
    checksum = hashlib.sha256(data).hexdigest()
    if checksum in seen:
        st.info(f'{file.name} terdeteksi sebagai salinan file yang sama.')
        continue
    seen.add(checksum)
    hashes.append(checksum)
    try:
        with st.spinner(f'Membaca {file.name}'):
            parsed,raw,ocr,warnings,source = read_input(file.name,data)
    except Exception as error:
        st.error(f'{file.name} belum terbaca. {error}')
        continue
    for warning in warnings:
        st.warning(f'{file.name} · {warning}')
    if ocr:
        st.warning(f'{file.name} · hasil OCR. Cocokkan semua baris dengan PDF asli sebelum konfirmasi.')
    if source is not None:
        profile = st.session_state.setdefault('mappings', {})
        signature = json.dumps(list(source.columns),ensure_ascii=False)
        with st.expander(f'Pemetaan kolom · {file.name}',expanded=True):
            aliases = {'Customer':['customer','pembeli','bill to'],'PO':['po','no. po','po number'],'Produk':['products','product','description','nama barang','produk'],'Qty':['qty','order qty','quantity'],'Satuan':['uom','satuan','unit'],'Tanggal_PO':['delivery on','delivery date','tanggal kirim'],'SKU':['sku','article no.','item code']}
            fields = [f for f in FIELDS if f not in ['Pilih','File','Kirim_Final','Tanggal_Nama_File']]
            mapping = {}
            for field in fields:
                options = [''] + list(source.columns)
                default = profile.get(signature,{}).get(field)
                if default is None:
                    default = next((c for c in source.columns if c.lower().strip() in aliases.get(field,[field.lower()])), '')
                mapping[field] = st.selectbox(LABELS.get(field,field),options,index=options.index(default),key=f'map:{i}:{field}')
            if st.button('Simpan pemetaan kolom',key=f'profile:{i}'):
                profile[signature] = mapping
                st.success('Pemetaan dipakai untuk header yang sama dalam sesi ini.')
        parsed = [dict({f:record.get(c,'') for f,c in mapping.items()},Pilih=True,Kirim_Final='') for record in source.to_dict('records')]
    elif raw:
        with st.expander(f'Teks yang terbaca · {file.name}'):
            st.text(raw)
    for row in parsed:
        row['File'] = f'{i+1} · {file.name}'
        for f in ('Tanggal_PO','Tanggal_Nama_File'):
            row[f] = date_display(parse_date(row.get(f,'')))
        rows.append(row)
    if not any(row.get('Produk') for row in parsed):
        st.warning(f'{file.name} · item belum terdeteksi. Tambahkan dari PDF asli di preview.')

if not rows:
    st.stop()
st.subheader('Cek hasil baca')
st.caption('Klik sel untuk mengoreksi. Tambahkan baris saat ada item yang belum terbaca. Isi Kirim Final setelah tanggal disepakati. Kosongkan Pilih untuk ongkir, draft, atau versi PO lama.')
edited = st.data_editor(frame(rows),num_rows='dynamic',hide_index=True,width='stretch',
    column_config={**{k:st.column_config.TextColumn(v) for k,v in LABELS.items() if k!='Pcs_per_Satuan'},
                   'Pcs_per_Satuan':st.column_config.NumberColumn('Pcs per satuan',min_value=1,step=1)},
    key='edit:'+':'.join(hashes))
records = edited.astype(object).where(pd.notna(edited),None).to_dict('records')
selected = [r for r in records if r['Pilih']]
issues = []
orders = {}
for i,row in enumerate(selected,1):
    row['Kirim_Final'] = parse_date(row['Kirim_Final'])
    required = all(str(row.get(field) or '').strip() for field in ('Customer','PO','Produk','Satuan','Kirim_Final'))
    if not required or not row['Qty'] or row['Qty']<=0:
        issues.append(f'Item dipilih #{i} belum lengkap. Cek customer, PO, produk, qty, satuan, dan tanggal final.')
    identity = (str(row['Customer']).strip().casefold(), str(row['PO']).replace(' ','').casefold())
    orders.setdefault(identity,set()).add(row['File'])
    unit = str(row['Satuan']).strip().upper()
    row['Satuan'] = unit
    pieces = 1 if unit in ('PC','PCS','EA') else row['Pcs_per_Satuan']
    row['Pcs_per_Satuan'] = pieces
    row['Total_Pcs'] = row['Qty']*pieces if row['Qty'] and pieces else None
for (_,po),files in orders.items():
    if len(files)>1:
        issues.append(f'PO {po} muncul dari lebih dari satu sumber. Pilih versi yang benar di preview.')
if not selected:
    st.info('Pilih minimal satu item.')
    st.stop()
if any(r['Total_Pcs'] is None for r in selected):
    st.info('Konversi pcs yang belum diketahui akan kosong di Excel. Qty asli tetap tampil.')
for issue in issues:
    st.warning(issue)
if issues or not st.checkbox('Saya sudah cek item, qty, satuan, dan tanggal kirim final.'):
    st.stop()

detail = pd.DataFrame(selected)
detail['Minggu'] = pd.to_datetime(detail['Kirim_Final']).map(lambda d:(d-timedelta(days=(d.weekday()+1)%7)).date())
tables = []
st.subheader('Rekap produksi')
for (customer,week),part in detail.groupby(['Customer','Minggu']):
    part = part.copy()
    if customer.strip().casefold()=='astro':
        part['Qty'] = part['Total_Pcs'].where(part['Total_Pcs'].notna(),part['Qty'])
        part['Satuan'] = part['Satuan'].where(part['Total_Pcs'].isna(),'PCS')
    part['SKU'] = part['SKU'].fillna('').astype(str)
    table = part.pivot_table(index=['SKU','Produk','Satuan'],columns='Kirim_Final',values='Qty',aggfunc='sum',fill_value=0,sort=True)
    dates = [(week+timedelta(days=n)).isoformat() for n in range(7)]
    table = table.reindex(columns=dates,fill_value=0)
    table['Total'] = table.sum(axis=1)
    table = table.rename(columns={d:date_display(d) for d in dates}).reset_index()
    title = f'{customer} | {date_display(week.isoformat())}–{date_display(dates[-1])}'
    tables.append((title,table))
    st.markdown(f'**{title}**')
    st.dataframe(table,hide_index=True,width='stretch')
message = []
for (customer,day),part in detail.groupby(['Customer','Kirim_Final']):
    message.append(f'*DELIVERY {customer.upper()} · {date_display(day)}*')
    for _,row in part.iterrows():
        amount = f"{row['Qty']:g} {row['Satuan']}"
        if row['Satuan'] not in ('PC','PCS','EA') and pd.notna(row['Total_Pcs']):
            amount += f" = {row['Total_Pcs']:g} pcs"
        target = f" · {row['Tujuan']}" if row['Tujuan'] else ''
        message.append(f"• {row['Produk']} — {amount}{target} (PO {row['PO']})")
    message.append('')
st.text_area('Teks WhatsApp',value='\n'.join(message),height=180)
st.download_button('Download rekap Excel',export(detail.drop(columns=['Minggu']),tables),'Rekap_PO_Produksi.xlsx',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
