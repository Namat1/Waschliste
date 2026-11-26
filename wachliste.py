import streamlit as st
import pandas as pd
import fitz, base64, json, os, hashlib, io
from datetime import date
from rapidfuzz import process, fuzz
from openai import OpenAI

st.set_page_config(page_title='Fahrzeugwäsche', page_icon='🚛', layout='wide')
NAMES = sorted(set('''Fuhlbrügge Postu Rudert Wendel Hirdina Janikiewicz Gnech Dürr Adler Stoltz Lewandowski Benabbes Doroszkiewicz Sarwatka Strehlow Suse Marouni Rheinschmitt Wisniewski Tumanow Wille Ganzera Swietoslawski Chege Seredynski Lämmel Hintz Anasco Davydenko Böhnke Guthmann Pabst Effenberger Engel Fechner Krull Schmieder Batkowski Likoonski Ohms Bläsing Bursian Hagen Buth Stuntebeck Auer Demuth Ludolf Maas Lange Holtz Quint Piepke Schlichting Scheil Hübner Wachnowski Zosel König Gheonea Singh Oszmian Heeser Glanz Biebow Zander Khalleefah Mirow Greve Schlutt Gaulke Kollmann Skerra Rutetzki Steckel Drews Linke Dammasch Kleiber Carstensen Ohlenroth Schulz Lefkih Boujraoui Gräper Maghraoui Trad Zouhair Alem Douahi Hmimssa Chakkor Hoang Le Nguyen Vo Bui Strzelecki Diallo'''.split()+['Pham Manh','Rahmani Filali']))
COLS=['Datum','Datei','Seite','Tour','Originalname','Fahrer','Status','Grund','Feierabend','Prüfen']
STATUS=['Ja','Nein','Keine Angabe','Gestrichen']
PROMPT='''Lies diese Seite einer deutschen handschriftlichen Fahrzeugwaschliste zeilenweise. Verwende die gedruckte Tour/Bereich exakt als Text. Gib jede Zeile mit einem Namen oder einer handschriftlichen Angabe zur Reinigung aus, auch rote Namenseinträge. Leere Zeilen und rote Schrägstriche ohne Namen ignorieren. Rote horizontale Durchstreichung als Gestrichen erfassen, niemals als Nein interpretieren. Wiederholungszeichen nur übernehmen wenn eindeutig. Name möglichst original transkribieren; nicht erfinden. Reinigung nur Ja/Nein bei expliziter Angabe, sonst Keine Angabe oder Gestrichen. Grund und Uhrzeit original, unleserlich als unklar. Datum nur vom Kopf, ansonsten leer. Markiere unsichere Einträge mit pruefen=true. Antworte ausschließlich als JSON-Objekt mit datum (YYYY-MM-DD oder leer), rows (Array mit tour, name, status, grund, uhrzeit, pruefen).'''

def extract(data, filename, key, model, fallback, names):
    client=OpenAI(api_key=key)
    result=[]
    document_date=''
    with fitz.open(stream=data,filetype='pdf') as doc:
        for i,page in enumerate(doc):
            pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
            encoded=base64.b64encode(pix.tobytes('png')).decode()
            response=client.chat.completions.create(model=model, response_format={'type':'json_object'}, messages=[{'role':'user','content':[{'type':'text','text':PROMPT+'\nMögliche Fahrernamen als Orientierung, nicht erzwingen: '+', '.join(names)},{'type':'image_url','image_url':{'url':'data:image/png;base64,'+encoded,'detail':'high'}}]}])
            obj=json.loads(response.choices[0].message.content)
            if obj.get('datum'):
                try: document_date=date.fromisoformat(obj['datum']).isoformat()
                except (ValueError,TypeError): pass
            for r in obj.get('rows',[]):
                raw=str(r.get('name') or '').strip(); match=process.extractOne(raw,names,scorer=fuzz.WRatio) if raw else None
                exact=next((n for n in names if n.casefold()==raw.casefold()),None)
                driver=exact or (match[0] if match and match[1]>=85 else raw)
                status=r.get('status','Keine Angabe'); status=status if status in STATUS else 'Keine Angabe'
                result.append([document_date or fallback,filename,i+1,str(r.get('tour') or ''),raw,driver,status,str(r.get('grund') or ''),str(r.get('uhrzeit') or ''),bool(r.get('pruefen')) or not exact or not document_date])
    return pd.DataFrame(result,columns=COLS)

st.title('🚛 Fahrzeugwäsche | Auswertung')
st.caption('PDF-Erkennung · Fahrerstammliste · Kontrolle · Wochenstatistik')
if 'data' not in st.session_state: st.session_state.data=pd.DataFrame(columns=COLS)
if 'seen' not in st.session_state: st.session_state.seen=set()
if 'revision' not in st.session_state: st.session_state.revision=0
with st.sidebar:
    st.header('Einstellungen')
    key=st.text_input('OpenAI API-Key',type='password',value=os.getenv('OPENAI_API_KEY',''))
    model=st.text_input('Vision-Modell',value='gpt-4.1')
    fallback=st.date_input('Ersatzdatum bei fehlendem PDF-Datum',value=date.today()).isoformat()
    names=sorted(set(x.strip() for x in st.text_area('Fahrerstammliste (eine Zeile pro Name)', '\n'.join(NAMES),height=250).splitlines() if x.strip()))
    st.caption(f'{len(names)} Fahrernamen')
    st.warning('Bei KI-Erkennung werden PDF-Seiten an die OpenAI API gesendet. Nur mit betrieblicher Freigabe und zulässiger Verarbeitung personenbezogener Daten nutzen. API-Kosten fallen separat an.')
    consent=st.checkbox('Ich bin zur Übermittlung berechtigt')
    if st.button('Alle Sitzungsdaten zurücksetzen'):
        st.session_state.data=pd.DataFrame(columns=COLS); st.session_state.seen=set(); st.session_state.revision+=1; st.rerun()

a,b,c=st.tabs(['PDF-Import','Einträge kontrollieren','Dashboard'])
with a:
    files=st.file_uploader('Waschlisten auswählen',type='pdf',accept_multiple_files=True)
    if st.button('PDFs erkennen',type='primary',disabled=not(files and key and consent and names)):
        for f in files:
            data=f.getvalue(); digest=hashlib.sha256(data).hexdigest()
            if digest in st.session_state.seen: st.info(f'{f.name}: bereits importiert'); continue
            try:
                with st.spinner(f'Erkenne {f.name} …'):
                    df=extract(data,f.name,key,model,fallback,names)
                st.session_state.data=pd.concat([st.session_state.data,df],ignore_index=True); st.session_state.seen.add(digest); st.session_state.revision+=1
                st.success(f'{f.name}: {len(df)} Einträge')
            except Exception as e: st.error(f'{f.name}: {e}')
    if files:
        chosen=st.selectbox('Original zur Kontrolle',range(len(files)),format_func=lambda i:files[i].name)
        try:
            with fitz.open(stream=files[chosen].getvalue(),filetype='pdf') as doc:
                p=st.number_input('PDF-Seite',1,len(doc),1); st.image(doc[int(p)-1].get_pixmap(matrix=fitz.Matrix(1.5,1.5)).tobytes('png'),width=700)
        except Exception as e: st.error(str(e))
    st.divider()
    saved=st.file_uploader('Gesicherte CSV wieder laden',type='csv')
    if saved and st.button('CSV übernehmen (ersetzt aktuelle Daten)'):
        try:
            df=pd.read_csv(saved,dtype=str,keep_default_na=False)
            if not set(COLS).issubset(df.columns): raise ValueError('Spalten fehlen')
            df['Prüfen']=df['Prüfen'].str.lower().isin(['true','1','ja']); df['Seite']=pd.to_numeric(df['Seite'],errors='coerce').fillna(1).astype(int)
            st.session_state.data=df[COLS]; st.session_state.seen=set(); st.session_state.revision+=1; st.success('Geladen')
        except Exception as e: st.error(str(e))
with b:
    st.info('Unsichere Einträge prüfen. Fahrer können über die Auswahlliste geändert werden. Häkchen nach Prüfung entfernen und Änderungen speichern.')
    options=sorted(set(names+st.session_state.data['Fahrer'].dropna().astype(str).tolist()+['']))
    edited=st.data_editor(st.session_state.data,key=f'edit{st.session_state.revision}',num_rows='dynamic',use_container_width=True,hide_index=True,column_config={'Fahrer':st.column_config.SelectboxColumn('Fahrer',options=options),'Status':st.column_config.SelectboxColumn('Status',options=STATUS),'Prüfen':st.column_config.CheckboxColumn('Prüfen'),'Datum':st.column_config.TextColumn('Datum (JJJJ-MM-TT)')})
    if st.button('Änderungen speichern',type='primary'):
        st.session_state.data=edited.copy(); st.session_state.revision+=1; st.rerun()
    st.download_button('CSV sichern',st.session_state.data.to_csv(index=False).encode('utf-8-sig'),'waschliste.csv','text/csv')
with c:
    df=st.session_state.data.copy()
    if df.empty: st.info('Noch keine Einträge vorhanden.')
    else:
        dt=pd.to_datetime(df['Datum'],errors='coerce'); iso=dt.dt.isocalendar(); df['KW']=iso.year.astype(str)+'-KW'+iso.week.astype(str).str.zfill(2)
        weeks=sorted(df.KW.unique()); selected=st.multiselect('Kalenderwochen',weeks,default=weeks)
        df=df[df.KW.isin(selected)]; valid=df[df.Status.isin(['Ja','Nein'])]; yes=int((valid.Status=='Ja').sum()); no=int((valid.Status=='Nein').sum())
        m=st.columns(5); m[0].metric('Gewaschen',yes); m[1].metric('Nicht gewaschen',no); m[2].metric('Waschquote',f'{yes/(yes+no):.1%}' if yes+no else '–'); m[3].metric('Ohne Angabe',int((df.Status=='Keine Angabe').sum())); m[4].metric('Prüfbedarf',int(df['Prüfen'].fillna(False).sum()))
        st.caption('Waschquote = Ja / (Ja + Nein). Gestrichene und fehlende Angaben werden nicht als Nein gewertet. Ungeprüfte Einträge sind vorläufig.')
        if not valid.empty:
            summary=valid.assign(Gewaschen=valid.Status.eq('Ja').astype(int),Nicht_gewaschen=valid.Status.eq('Nein').astype(int)).groupby(['KW','Fahrer'],dropna=False)[['Gewaschen','Nicht_gewaschen']].sum().reset_index(); summary['Waschquote']=summary.Gewaschen/(summary.Gewaschen+summary.Nicht_gewaschen)
            st.subheader('Fahrer je Kalenderwoche'); st.dataframe(summary,use_container_width=True,hide_index=True,column_config={'Waschquote':st.column_config.NumberColumn(format='percent')})
            st.subheader('Keine dokumentierte Wäsche in der Kalenderwoche'); st.dataframe(summary[summary.Gewaschen.eq(0)],hide_index=True,use_container_width=True); st.caption('Nur Fahrer mit mindestens einem dokumentierten Nein; keine Aussage über nicht hochgeladene Tage.')
            st.subheader('Gründe für unterlassene Wäschen'); reasons=valid[valid.Status.eq('Nein')].Grund.fillna('').replace('','Keine Angabe').value_counts(); st.bar_chart(reasons)
        st.subheader('Auffälligkeiten'); mask=df.Status.eq('Nein') & (df.Grund.fillna('').str.contains(r'sauber|termin',case=False,regex=True)|df.Grund.fillna('').str.strip().eq('')); st.dataframe(df[mask],hide_index=True,use_container_width=True)
        out=io.BytesIO()
        with pd.ExcelWriter(out,engine='openpyxl') as writer:
            df.to_excel(writer,sheet_name='Einträge',index=False)
            if not valid.empty: summary.to_excel(writer,sheet_name='Fahrer je KW',index=False)
        st.download_button('Excel-Auswertung herunterladen',out.getvalue(),'waschauswertung.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
