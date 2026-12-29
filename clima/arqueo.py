"""Plantilla de arqueo de lotes (Excel): lo que sabe el panel + columnas para corregir. Se genera en cada corrida."""
import json
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, Protection
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter as L
def estado(r):
    g=r.get('seg')
    if not g: return 'Sin registro'
    if g['cat']=='sembrado': return 'Sembrado'
    if g.get('entregado'): return 'Entregado'
    return 'En proceso' if g.get('labores') else (g.get('estado_prep') or 'Tamo')
def alerta(r,e):
    g=r.get('seg') or {}; a=[]
    dias=g.get('dias'); rec=g.get('rec'); sie=g.get('siembra')
    if e=='Sin registro': a.append('Sin registro')
    if e=='Sembrado':
        if dias is not None and dias>130 and not rec: a.append(f'Sembrado de {dias} días sin recolección')
        if rec and sie and rec>sie: a.append('Tiene recolección posterior a la siembra')
    if e=='En proceso' and dias is not None and dias>120: a.append(f'En proceso con {dias} días desde la recolección')
    if e=='Tamo' and dias is not None and dias>100: a.append(f'Tamo con {dias} días')
    if dias is not None and dias<0: a.append('Días negativos')
    return '; '.join(a)


def generar(T, destino):
    rows=[]
    for r in T:
        g=r.get('seg') or {}; e=estado(r)
        rows.append([r['lote'],r['hacienda'],r.get('area_ha'),e,g.get('siembra') or '',g.get('rec') or '',alerta(r,e)])
    rows.sort(key=lambda x:(x[6]=='',x[1],x[0]))
    wb=Workbook();ws=wb.active;ws.title='Arqueo'
    thin=Side(style='thin',color='C9D1DC');bd=Border(left=thin,right=thin,top=thin,bottom=thin)
    gris=PatternFill('solid',fgColor='EEF1F5');bl=PatternFill('solid',fgColor='FFFFFF');hg=PatternFill('solid',fgColor='1B2430');hb=PatternFill('solid',fgColor='1F6FD1');al=PatternFill('solid',fgColor='FFE8CC')
    ws['A1']='Arqueo de lotes – Organización Pajonales';ws['A1'].font=Font(bold=True,size=14)
    ws['A2']='Fecha del arqueo:';ws['A2'].font=Font(bold=True);ws['C2']=date.today();ws['C2'].number_format='yyyy-mm-dd';ws['C2'].fill=PatternFill('solid',fgColor='FFF9DB')
    ws['E2']='Realizado por:';ws['E2'].font=Font(bold=True);ws['F2'].fill=PatternFill('solid',fgColor='FFF9DB')
    ws['A3']='Si el lote está bien déjalo en blanco o pon "Sí". Si algo está mal pon "Corregir" y llena SOLO lo que cambia (lo vacío queda como está). Fechas: AAAA-MM-DD.'
    ws['A3'].font=Font(italic=True,color='555555')
    H=['Lote','Hacienda','Área (ha)','Estado actual','Siembra actual','Recolección actual','Por revisar','¿Correcto?','Estado real','Siembra real','Recolección real','Labores realizadas','Comentario']
    hr=5
    for i,h in enumerate(H,1):
        c=ws.cell(hr,i,h);c.font=Font(bold=True,color='FFFFFF');c.fill=hg if i<=7 else hb;c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True);c.border=bd
    ws.row_dimensions[hr].height=32
    for k,r in enumerate(rows):
        n=hr+1+k
        for i,v in enumerate(r,1):
            c=ws.cell(n,i,v);c.border=bd;c.fill=gris;c.protection=Protection(locked=True)
            if i==3:c.number_format='0.00'
            if i==7 and v:c.fill=al
        for i in range(8,14):
            c=ws.cell(n,i);c.border=bd;c.fill=bl;c.protection=Protection(locked=False)
            if i in(10,11):c.number_format='yyyy-mm-dd'
    last=hr+len(rows)
    dv1=DataValidation(type='list',formula1='"Sí,Corregir"',allow_blank=True);dv2=DataValidation(type='list',formula1='"Sembrado,Tamo,En proceso,Entregado,Sin registro"',allow_blank=True)
    dv3=DataValidation(type='date',operator='greaterThan',formula1='36526',allow_blank=True,showErrorMessage=True,errorTitle='Fecha',error='Escribe una fecha válida, por ejemplo 2026-12-29')
    for dv in(dv1,dv2,dv3):ws.add_data_validation(dv)
    dv1.add(f'H{hr+1}:H{last}');dv2.add(f'I{hr+1}:I{last}');dv3.add(f'J{hr+1}:K{last}')
    for col,w in zip('ABCDEFGHIJKLM',[9,11,9,14,13,15,42,12,14,13,15,26,30]):ws.column_dimensions[col].width=w
    ws.freeze_panes=ws.cell(hr+1,2);ws.auto_filter.ref=f'A{hr}:M{last}'
    ws.protection.sheet=True;ws.protection.autoFilter=False;ws.protection.sort=False;ws.protection.formatColumns=False
    ws.protection.formatCells=False
    ws.cell(2,3).protection=Protection(locked=False);ws.cell(2,6).protection=Protection(locked=False)
    ws.sheet_view.zoomScale=100
    wb.save(destino)
    print(f"[arqueo] {destino}: {len(rows)} lotes, {sum(1 for r in rows if r[6])} con alerta")
