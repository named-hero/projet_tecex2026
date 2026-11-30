"""Interface visuelle du spectromètre PHS3910, version intégrée (v6).
Lancement : python3 interface_spectrometre_v6.py
Dépendances : Tkinter, Pillow, numpy, scipy, rawpy (lecture des DNG). Capture locale JPEG + DNG via libcamera/rpicam.
Calcul : dossier spectro/ (lecture des images, calibration, traitement). Cette interface ne fait que l'affichage.

Structure du fichier (dans l'ordre) :
  outils communs      accès au calcul, lecture des images, graphiques sur Canvas Tk (xy_plot)
  01 Acquisition      réglages caméra, aperçu, essai, voyant de saturation, trois acquisitions (noir, sans filtre, avec filtre)
  02 Calibration      lasers : positions des raies, ajustement de λ(x), sauvegarde et chargement
  03 Analyse          transmission, longueurs d'onde de coupure et incertitudes, export
"""
import json
import math
import shutil
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import numpy as np
    from spectro import calibration, config as CFG, lecture, saturation, spectre_ref, traitement
    SPECTRO_ERREUR = None
except Exception as exc:                       # numpy, scipy ou le dossier spectro/ absent
    np = None
    SPECTRO_ERREUR = exc

BG = '#0B0B0E'
PANEL = '#17171C'
PANEL2 = '#202027'
RED = '#E63946'
RED_DARK = '#A91E2C'
TEXT = '#F5F5F7'
MUTED = '#A9A9B2'
VOYANT = {'vert': '#3DDC84', 'orange': '#FFB020', 'rouge': '#FF4D5A', 'bleu': '#4DA3FF'}
CANAUX = ('#FF5A5F', '#4CD964', '#4DA3FF')      # R, G, B


# Conversion visuelle fournie sur Moodle (adaptée du code de Dan Bruton).
# Ne sert ni à la calibration ni à la mesure d'intensité.
def wavelength_to_rgb(wavelength, gamma=0.8):
    w = float(wavelength)
    if 380 <= w <= 440:
        a = 0.3 + 0.7*(w-380)/60
        r,g,b = (440-w)/60*a,0,a
    elif 440 < w <= 490: r,g,b = 0,(w-440)/50,1
    elif 490 < w <= 510: r,g,b = 0,1,(510-w)/20
    elif 510 < w <= 580: r,g,b = (w-510)/70,1,0
    elif 580 < w <= 645: r,g,b = 1,(645-w)/65,0
    elif 645 < w <= 750: r,g,b = 0.3+0.7*(750-w)/105,0,0
    else: r,g,b = 0,0,0
    return tuple(int(255*c**gamma) for c in (r,g,b))

def spectral_color(w):
    return '#%02x%02x%02x' % wavelength_to_rgb(w)

def spectral_band(parent):
    tk.Label(parent,text='Repère visuel des longueurs d’onde (nm)',bg=PANEL,fg=MUTED).pack(anchor='w',pady=(8,0))
    c=tk.Canvas(parent,height=43,bg=PANEL,highlightthickness=0)
    c.pack(fill='x')
    def draw(event=None):
        c.delete('all'); width=c.winfo_width()-36
        if width<10: return
        for i in range(width):
            x=18+i
            c.create_line(x,3,x,21,fill=spectral_color(400+300*i/max(1,width-1)))
        for nm in range(400,701,50):
            x=18+width*(nm-400)/300
            c.create_text(x,33,text=str(nm),fill=TEXT,font=('Arial',8))
    c.bind('<Configure>',draw)
    return c

root = tk.Tk()
root.title('Spectromètre PHS3910 | Interface')
root.geometry('1200x850')
root.minsize(880, 620)
root.configure(bg=BG)

style = ttk.Style(root)
style.theme_use('clam')
style.configure('TNotebook', background=BG, borderwidth=0)
style.configure('TNotebook.Tab', background=PANEL2, foreground=MUTED,
                font=('Arial', 12, 'bold'), padding=(26, 13), borderwidth=0)
style.map('TNotebook.Tab', background=[('selected', RED_DARK)],
          foreground=[('selected', TEXT)])
style.configure('TFrame', background=BG)

header = tk.Frame(root, bg=BG, padx=26, pady=20)
header.pack(fill='x')
tk.Label(header, text='◉  SPECTROMÈTRE', bg=BG, fg=TEXT,
         font=('Arial', 23, 'bold')).pack(side='left')
tk.Label(header, text='PHS3910  •  Prototype de laboratoire', bg=BG,
         fg=MUTED, font=('Arial', 11)).pack(side='right')
tk.Frame(root, bg=RED, height=3).pack(fill='x')

notebook = ttk.Notebook(root)
notebook.pack(fill='both', expand=True, padx=18, pady=16)

status = tk.StringVar(value='Interface prête')

def panel(parent, title, subtitle=None):
    frame = tk.Frame(parent, bg=PANEL, padx=19, pady=17,
                     highlightbackground='#303039', highlightthickness=1)
    tk.Label(frame, text=title, bg=PANEL, fg=TEXT,
             font=('Arial', 15, 'bold')).pack(anchor='w')
    if subtitle:
        tk.Label(frame, text=subtitle, bg=PANEL, fg=MUTED,
                 font=('Arial', 10), wraplength=650, justify='left').pack(anchor='w', pady=(5, 13))
    return frame

def button(parent, label, command=None, accent=False):
    """Bouton plat dessiné avec un Label : tk.Button ignore bg et fg sous macOS (texte blanc sur fond blanc),
    un Label garde les couleurs sur tous les systèmes."""
    base = RED if accent else PANEL2
    action = command or (lambda: pending(label))
    b = tk.Label(parent, text=label, bg=base, fg=TEXT, padx=14, pady=10, cursor='hand2', font=('Arial', 10, 'bold'))
    def release(e):
        b.configure(bg='#2B2B34' if not accent else RED)
        if 0 <= e.x < b.winfo_width() and 0 <= e.y < b.winfo_height(): action()
    b.bind('<Enter>', lambda e: b.configure(bg=RED_DARK if accent else '#2B2B34'))
    b.bind('<Leave>', lambda e: b.configure(bg=base))
    b.bind('<ButtonPress-1>', lambda e: b.configure(bg=RED_DARK))
    b.bind('<ButtonRelease-1>', release)
    b.invoke = action
    return b

def pending(action):
    status.set(f'« {action} » : fonction à connecter au module correspondant')
    messagebox.showinfo('Prototype visuel',
                        f'Le bouton « {action} » est prêt visuellement.\n'
                        'La fonction caméra/calibration/traitement sera ajoutée lors de l’intégration.')

def placeholder(parent, text, height=220):
    canvas = tk.Canvas(parent, bg='#101015', height=height, highlightthickness=1,
                       highlightbackground='#35353D')
    canvas.pack(fill='both', expand=True, pady=(10, 0))
    canvas.create_text(350, height//2, text=text, fill=MUTED,
                       font=('Arial', 12), width=600, justify='center')
    return canvas


# ---------------------------------------------------------------- outils communs (calcul, fichiers, graphiques)
def need_spectro():
    """Lève une erreur claire si numpy, scipy ou le dossier spectro/ manquent."""
    if SPECTRO_ERREUR is not None:
        raise RuntimeError(f'Modules de calcul indisponibles : {SPECTRO_ERREUR}\n'
                           'Installer : pip install numpy scipy rawpy pillow')

def num(text, default=0):
    text = text.strip().replace(',', '.')
    return float(text) if text else default

def current_roi():
    """Zone utile en lignes du capteur : None (bande centrale automatique) si début = 0 et fin vide."""
    try:
        y0 = int(num(analysis_params['roi_y0'].get())); y1 = int(num(analysis_params['roi_y1'].get()))
    except ValueError:
        raise ValueError('ROI y : nombres entiers attendus (début 0 et fin vide = bande centrale automatique).')
    return None if (y0 == 0 and y1 == 0) else (y0, y1 or None)

def sources(files):
    """Fichiers à lire pour le calcul : le DNG si possible, sinon l'aperçu JPEG (moins précis)."""
    need_spectro()
    out, repli = [], False
    for f in files:
        if f.get('raw') and lecture.rawpy_disponible(): out.append(f['raw'])
        else:
            out.append(f['preview']); repli = repli or bool(f.get('raw'))
    if repli: status.set('rawpy absent : calcul à partir du JPEG (moins précis). Installer : pip install rawpy')
    return out

def show_image(widget,path,size=(480,180)):
    from PIL import Image, ImageTk
    if str(path).lower().endswith('.dng'):
        im=lecture.apercu(path,size)
    else:
        with Image.open(path) as im0:
            im=im0.convert('RGB'); im.thumbnail(size)
    photo=ImageTk.PhotoImage(im)
    widget.configure(image=photo,text='',height=0); widget.image=photo

def _ticks(lo, hi, n=5):
    span = hi - lo
    if not span > 0: return [lo], 1.0
    step = 10 ** math.floor(math.log10(span / n))
    for m in (1, 2, 5, 10):
        if span / (step * m) <= n: step *= m; break
    t, out = math.ceil(lo / step - 1e-9) * step, []
    while t <= hi + 1e-9: out.append(t); t += step
    return out, step

def _fmt_tick(v, step):
    d = max(0, -int(math.floor(math.log10(step)))) if step < 1 else 0
    return f'{v:.{d}f}'

def _runs(mask):
    idx = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(int), [0]))))
    return list(zip(idx[::2], idx[1::2]))

def xy_plot(cv, series, xlabel='', ylabel='', xlim=None, ylim=None, vlines=(), hlines=(), shades=(), bands=(), legend=(), message=None):
    """Graphique simple sur un Canvas Tk. series : dict(x, y, color, width, dash). shades : (x, masque, couleur).
    bands : (x, ybas, yhaut, couleur). vlines : dict(x, color, label, xerr, y). hlines : dict(y, color, dash, label)."""
    cv.delete('all')
    w, h = cv.winfo_width(), cv.winfo_height()
    if w < 120 or h < 80: return
    if message or not series:
        cv.create_text(w/2, h/2, text=message or 'En attente du traitement', fill=MUTED, font=('Arial', 12), width=w-80, justify='center'); return
    L, R, T, B = 56, 14, 12 + (16 if legend else 0), 36
    x0, x1, y0, y1 = L, w - R, h - B, T
    xs = np.concatenate([s['x'][np.isfinite(s['y'])] for s in series])
    ys = np.concatenate([s['y'][np.isfinite(s['y'])] for s in series])
    if xs.size == 0:
        cv.create_text(w/2, h/2, text='Aucune donnée valide', fill=MUTED, font=('Arial', 12)); return
    xl0, xl1 = xlim if xlim else (float(xs.min()), float(xs.max()))
    yl0, yl1 = ylim if ylim else (float(ys.min()), float(ys.max()))
    if not xl1 > xl0: xl1 = xl0 + 1
    if not yl1 > yl0: yl1 = yl0 + 1
    fx = lambda x: x0 + (x - xl0) / (xl1 - xl0) * (x1 - x0)
    fy = lambda y: y0 - (np.clip(y, yl0, yl1) - yl0) / (yl1 - yl0) * (y0 - y1)
    tx, sx = _ticks(xl0, xl1); ty, sy = _ticks(yl0, yl1)
    for v in ty:
        py = fy(v); cv.create_line(x0, py, x1, py, fill='#26262E'); cv.create_text(x0-6, py, text=_fmt_tick(v, sy), anchor='e', fill=MUTED, font=('Arial', 8))
    for v in tx:
        px = fx(v); cv.create_line(px, y0, px, y0+4, fill=MUTED); cv.create_text(px, y0+13, text=_fmt_tick(v, sx), fill=MUTED, font=('Arial', 8))
    for x, mask, color in shades:
        for a, b in _runs(mask):
            cv.create_rectangle(fx(x[a]), y1, fx(x[b-1]), y0, fill=color, outline='')
    for x, lo, hi, color in bands:
        ok = np.isfinite(lo) & np.isfinite(hi)
        for a, b in _runs(ok):
            k = max(1, (b - a) // 600)
            ii = np.arange(a, b, k)
            pts = [(fx(x[i]), fy(hi[i])) for i in ii] + [(fx(x[i]), fy(lo[i])) for i in ii[::-1]]
            if len(pts) >= 3: cv.create_polygon([c for p in pts for c in p], fill=color, outline='')
    for hl in hlines:
        py = fy(hl['y']); cv.create_line(x0, py, x1, py, fill=hl.get('color', MUTED), dash=hl.get('dash', (4, 3)))
        if hl.get('label'): cv.create_text(x1-4, py-8, text=hl['label'], anchor='e', fill=hl.get('color', MUTED), font=('Arial', 8))
    cv.create_line(x0, y1, x0, y0, x1, y0, fill=MUTED, width=2)
    for s in series:
        ok = np.isfinite(s['y'])
        for a, b in _runs(ok):
            k = max(1, (b - a) // 1200)
            ii = np.arange(a, b, k)
            if len(ii) >= 2:
                cv.create_line([c for i in ii for c in (fx(s['x'][i]), fy(s['y'][i]))], fill=s.get('color', TEXT), width=s.get('width', 1.5), dash=s.get('dash'))
    for vl in vlines:
        px = fx(vl['x']); cv.create_line(px, y1, px, y0, fill=vl.get('color', RED), width=1.5)
        if vl.get('xerr'):
            py = fy(vl['y']); cv.create_line(fx(vl['x']-vl['xerr']), py, fx(vl['x']+vl['xerr']), py, fill=vl.get('color', RED), width=3)
        if vl.get('label'): cv.create_text(px+4, y1+8, text=vl['label'], anchor='w', fill=vl.get('color', RED), font=('Arial', 9, 'bold'))
    cv.create_text(12, (y0+y1)/2, text=ylabel, fill=TEXT, angle=90)
    cv.create_text((x0+x1)/2, h-10, text=xlabel, fill=TEXT)
    lx = x0
    for text, color, dash in legend:
        cv.create_line(lx, 10, lx+22, 10, fill=color, width=2, dash=dash)
        t = cv.create_text(lx+26, 10, text=text, anchor='w', fill=MUTED, font=('Arial', 8)); lx = cv.bbox(t)[2] + 14


# 1. ACQUISITION : paramètres et fichiers partagés
acq = ttk.Frame(notebook)
notebook.add(acq, text='01   Acquisition')
acq.columnconfigure(0, weight=2); acq.columnconfigure(1, weight=1)
acq.rowconfigure(0, weight=1)
cam = panel(acq, 'CAMÉRA', 'Aperçu natif sur le Pi ; dernière image dans cette fenêtre.')
cam.grid(row=0,column=0,sticky='nsew',padx=5,pady=5)
view = tk.Label(cam,bg='#101015',fg=MUTED,text='Aucune image',height=8)
view.pack(fill='both',expand=True)
settings = panel(acq,'PARAMÈTRES CAMÉRA')
settings.grid(row=0,column=1,sticky='nsew',padx=5,pady=5)
params = {}
entries = []                 # champs à verrouiller : (widget, état normal)
MODES = {'Auto (défaut rpicam)': None, '4056 x 3040 (plein)': '4056:3040:12', '2028 x 1520 (bin 2x2)': '2028:1520:12'}
NUM_KEYS = ('exposure_us','gain','awb_r','awb_b','frames','timeout_ms','sharpness','contrast','brightness','saturation')
for key,label,default in [('exposure_us','Exposition (µs)','10000'),('gain','Gain analogique','1'),('awb_r','Balance rouge','1'),('awb_b','Balance bleue','1'),('frames','Nombre d’images','1')]:
    r=tk.Frame(settings,bg=PANEL); r.pack(fill='x',pady=3)
    tk.Label(r,text=label,bg=PANEL,fg=TEXT).pack(side='left')
    v=tk.StringVar(value=default); params[key]=v
    e=tk.Entry(r,textvariable=v,width=9); e.pack(side='right'); entries.append((e,'normal'))

# Réglages avancés : ajoutés sous les cinq réglages, repliés par défaut (la disposition d'origine est inchangée)
adv_btn = tk.Label(settings,text='Réglages avancés ▸',bg=PANEL,fg=MUTED,anchor='w',cursor='hand2',padx=4,pady=4)
adv_btn.bind('<Button-1>',lambda e:toggle_advanced())
adv_btn.pack(fill='x',pady=(6,0))
adv_wrap = tk.Frame(settings,bg=PANEL)
adv_canvas = tk.Canvas(adv_wrap,bg=PANEL,highlightthickness=0,height=165)
adv_bar = ttk.Scrollbar(adv_wrap,orient='vertical',command=adv_canvas.yview)
adv_bar.pack(side='right',fill='y'); adv_canvas.pack(side='left',fill='both',expand=True)
adv_canvas.configure(yscrollcommand=adv_bar.set)
adv_inner = tk.Frame(adv_canvas,bg=PANEL)
adv_window = adv_canvas.create_window((0,0),window=adv_inner,anchor='nw')
adv_inner.bind('<Configure>',lambda e:adv_canvas.configure(scrollregion=adv_canvas.bbox('all')))
adv_canvas.bind('<Configure>',lambda e:adv_canvas.itemconfigure(adv_window,width=e.width))
def _wheel(e):
    adv_canvas.yview_scroll(-1 if (e.delta>0 or e.num==4) else 1,'units')
for ev in ('<MouseWheel>','<Button-4>','<Button-5>'): adv_canvas.bind(ev,_wheel); adv_inner.bind(ev,_wheel)
for key,label,default,choices in [
        ('timeout_ms','Délai avant capture (ms)','1000',None),
        ('mode','Mode capteur','Auto (défaut rpicam)',list(MODES)),
        ('denoise','Réduction de bruit','off',['off','cdn_off','cdn_fast','cdn_hq','auto']),
        ('hflip','Miroir horizontal','Non',['Non','Oui']),
        ('vflip','Miroir vertical','Non',['Non','Oui']),
        ('sharpness','Netteté (JPEG)','0',None),
        ('contrast','Contraste (JPEG)','1',None),
        ('brightness','Luminosité (JPEG)','0',None),
        ('saturation','Saturation (JPEG)','1',None)]:
    r=tk.Frame(adv_inner,bg=PANEL); r.pack(fill='x',pady=3)
    tk.Label(r,text=label,bg=PANEL,fg=TEXT).pack(side='left')
    v=tk.StringVar(value=default); params[key]=v
    if choices: e=ttk.Combobox(r,textvariable=v,values=choices,state='readonly',width=19); entries.append((e,'readonly'))
    else: e=tk.Entry(r,textvariable=v,width=9); entries.append((e,'normal'))
    e.pack(side='right')
    for ev in ('<MouseWheel>','<Button-4>','<Button-5>'): r.bind(ev,_wheel)
def toggle_advanced():
    if adv_wrap.winfo_ismapped():
        adv_wrap.pack_forget(); adv_btn.configure(text='Réglages avancés ▸')
    else:
        adv_wrap.pack(fill='x',after=adv_btn); adv_btn.configure(text='Réglages avancés ▾')

locked=None
records={}
preview_process=None
session=Path.home()/'spectrometre_mesures'/time.strftime('%Y%m%d_%H%M%S')
def read_settings():
    """Lit et valide les réglages de la caméra (champs de l'onglet 01). Retourne un dictionnaire."""
    d={}
    for k,v in params.items():
        d[k]=num(v.get(),float('nan')) if k in NUM_KEYS else v.get()
        if k in NUM_KEYS and d[k]!=d[k]: raise ValueError('Réglage vide ou non numérique : '+k)
    for k in ('exposure_us','frames','timeout_ms'):
        if not d[k].is_integer(): raise ValueError('Exposition, nombre d’images et délai : entiers requis')
        d[k]=int(d[k])
    if not (0<d['exposure_us'] and 1<=d['frames']<=20 and d['gain']>=1 and d['awb_r']>0 and d['awb_b']>0): raise ValueError('Paramètres invalides (1 à 20 images, gain ≥ 1).')
    if not (100<=d['timeout_ms']<=60000 and d['sharpness']>=0 and d['contrast']>=0 and -1<=d['brightness']<=1 and d['saturation']>=0):
        raise ValueError('Réglages avancés invalides (délai de 100 à 60000 ms, luminosité de -1 à 1, autres valeurs positives).')
    return d
def lock_settings():
    """Fige les réglages : les trois mesures (noir, sans filtre, avec filtre) doivent avoir les mêmes."""
    global locked
    try: locked=read_settings()
    except Exception as e: messagebox.showerror('Réglages',str(e)); return
    for e,_ in entries: e.configure(state='disabled')
    status.set('Réglages verrouillés pour les trois mesures')
def unlock_settings():
    global locked
    locked=None
    for e,etat in entries: e.configure(state=etat)
    status.set('Réglages libres ; refaire les trois mesures si modifiés')
def command(kind):
    for prefix in ('libcamera','rpicam'):
        exe=shutil.which(prefix+'-'+kind)
        if exe: return exe
    raise RuntimeError('Commande caméra absente : utiliser le Raspberry Pi ou importer une image.')
def camera_args(d):
    a=['--shutter',str(d['exposure_us']),'--gain',str(d['gain']),'--awbgains',f"{d['awb_r']},{d['awb_b']}",
       '--denoise',d['denoise'],'--sharpness',str(d['sharpness']),'--contrast',str(d['contrast']),
       '--brightness',str(d['brightness']),'--saturation',str(d['saturation'])]
    if MODES.get(d['mode']): a+=['--mode',MODES[d['mode']]]
    if d['hflip']=='Oui': a.append('--hflip')
    if d['vflip']=='Oui': a.append('--vflip')
    return a
def stop_preview():
    global preview_process
    if preview_process and preview_process.poll() is None:
        preview_process.terminate()
        try: preview_process.wait(timeout=3)
        except subprocess.TimeoutExpired: preview_process.kill(); preview_process.wait()
    preview_process=None

def start_preview():
    global preview_process
    try:
        stop_preview(); preview_process=subprocess.Popen([command('hello'),'-t','0']+camera_args(locked or read_settings()))
        status.set('Aperçu natif caméra ouvert (fenêtre séparée)')
    except Exception as e: messagebox.showerror('Caméra',str(e))

def capture_files(name,d):
    """Prend d['frames'] images avec rpicam-still : un JPEG (aperçu) et un DNG (calcul) chacune, dans le dossier de session."""
    stop_preview(); session.mkdir(parents=True,exist_ok=True)
    folder=session/(name+'_'+str(time.time_ns())); folder.mkdir()
    files=[]
    for i in range(d['frames']):
        status.set(f"{name} : image {i+1} sur {d['frames']} en cours"); root.update_idletasks()
        path=folder/f'{i+1:02d}.jpg'
        subprocess.run([command('still'),'--nopreview','--raw','-t',str(d['timeout_ms']),'-o',str(path)]+camera_args(d),check=True,timeout=max(30,d['exposure_us']/1e6+d['timeout_ms']/1000+20))
        raw=path.with_suffix('.dng')
        if not raw.exists(): raise RuntimeError('DNG non trouvé : vérifier la version de libcamera.')
        files.append({'preview':str(path),'raw':str(raw)})
    return files
button(settings,'Verrouiller',lock_settings,True).pack(fill='x',pady=4)
button(settings,'Déverrouiller',unlock_settings).pack(fill='x',pady=4)
tk.Label(settings,text='Le gain amplifie le signal (comme l’ISO). La balance des blancs reste fixe.\nLe JPEG sert à l’aperçu ; le calcul utilise le DNG.',bg=PANEL,fg=MUTED,justify='left').pack(anchor='w')

# Voyant de saturation et profil I(x) de la dernière image (ajouts sous l'image)
def test_capture():
    """Une image d'essai avec les réglages affichés (sans verrouillage, non enregistrée comme mesure) pour régler l'exposition."""
    try:
        d=read_settings(); d['frames']=1
        files=capture_files('essai',d)
        show_image(view,files[0]['preview'])
        update_readout(files)
        status.set('Image d’essai : ajuster l’exposition jusqu’au voyant vert, puis verrouiller')
    except Exception as e: messagebox.showerror('Essai',str(e))
controls=tk.Frame(cam,bg=PANEL); controls.pack(fill='x')
button(controls,'Démarrer',start_preview,True).pack(side='left'); button(controls,'Arrêter',stop_preview).pack(side='left',padx=5)
button(controls,'Essai (1 image)',test_capture).pack(side='left')
sat_var=tk.StringVar(value='Saturation : aucune image')
sat_lbl=tk.Label(cam,textvariable=sat_var,bg=PANEL,fg=MUTED,anchor='w',justify='left'); sat_lbl.pack(fill='x',pady=(6,0))
prof_canvas=tk.Canvas(cam,bg='#101015',height=110,highlightthickness=0); prof_canvas.pack(fill='x',pady=(4,0))
profile_state={'p':None}
def draw_profile(event=None):
    """Dessine le profil I(x) par canal (R, V, B) de la dernière image, avec les seuils orange et rouge."""
    c=prof_canvas; c.delete('all'); w,h=c.winfo_width(),c.winfo_height()
    if w<80 or h<50: return
    L,R,T,B=40,8,6,16
    p=profile_state['p']
    c.create_line(L,T,L,h-B,w-R,h-B,fill=MUTED)
    if p is None:
        c.create_text(w/2,h/2,text='Profil I(x) après une capture ou un essai',fill=MUTED); return
    x=p['x']; xmax=float(x[-1]) or 1.0
    fx=lambda v:L+v/xmax*(w-L-R); fy=lambda v:(h-B)-min(max(v,0),1.05)/1.05*(h-B-T)
    c.create_line(L,fy(CFG.CIBLE_MAX_BON),w-R,fy(CFG.CIBLE_MAX_BON),fill=VOYANT['orange'],dash=(3,3))
    c.create_line(L,fy(CFG.SEUIL_SAT),w-R,fy(CFG.SEUIL_SAT),fill=VOYANT['rouge'],dash=(3,3)); c.create_text(L-4,fy(CFG.SEUIL_SAT),text=f'{CFG.SEUIL_SAT:.0%}',anchor='e',fill=VOYANT['rouge'],font=('Arial',7))
    c.create_text(L-4,fy(0),text='0',anchor='e',fill=MUTED,font=('Arial',7))
    k=max(1,len(x)//800)
    for ch in range(3):
        c.create_line([v for i in range(0,len(x),k) for v in (fx(x[i]),fy(p['I'][i,ch]))],fill=CANAUX[ch])
    c.create_text((L+w-R)/2,h-6,text='Position x (pixels) ; intensité linéaire R, V, B',fill=MUTED,font=('Arial',7))
prof_canvas.bind('<Configure>',draw_profile)
def update_readout(files,dark=False):
    """Voyant de saturation et profil de la première image. Retourne (profil, couleur, texte) ou None.
    dark : image du noir, jugée sur l'absence de signal et non sur la plage cible."""
    try:
        need_spectro()
        p=lecture.profil_image(sources(files[:1])[0],current_roi())
    except Exception as e:
        sat_var.set(f'Saturation non évaluée : {e}'); sat_lbl.configure(fg=MUTED); profile_state['p']=None; draw_profile(); return None
    ind=saturation.indicateurs(p); col,txt=saturation.statut(ind)
    if dark:
        pic=float(p['pic'].max())
        col,txt=('rouge',f'ATTENTION : du signal dans le noir (pic {100*pic:.0f} %). Bloquer toute la lumière.') if pic>CFG.SEUIL_NOIR_MAX else ('vert',f'Noir correct (pic {100*pic:.1f} %).')
    sat_var.set('● '+txt+'\n'+saturation.resume_texte(ind)); sat_lbl.configure(fg=VOYANT[col])
    profile_state['p']=p; draw_profile()
    return p,col,txt

cards=tk.Frame(acq,bg=BG); cards.grid(row=1,column=0,columnspan=2,sticky='ew')
acq_states={}
def acquire(name,widget,state,importing=False):
    """Acquiert ou importe les images d'une des trois cartes (noir, reference, filtre), les enregistre dans records et affiche le voyant."""
    try:
        if importing:
            paths=filedialog.askopenfilenames(filetypes=[('Images','*.dng *.jpg *.jpeg *.png *.tif *.tiff'),('Tous les fichiers','*')])
            if not paths: return
            files=[{'preview':p,'raw':p if p.lower().endswith('.dng') else None} for p in paths]; d=None
        else:
            if locked is None: raise ValueError('Verrouiller les réglages avant les acquisitions.')
            d=dict(locked); files=capture_files(name,d)
        show_image(widget,files[0]['preview'],(220,90)); show_image(view,files[0]['preview'])
        records[name]={'files':files,'settings':d}; session.mkdir(parents=True,exist_ok=True)
        (session/'acquisitions.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
        info=update_readout(files,dark=(name=='noir'))
        base=('Importé' if importing else 'Acquis')+f" : {len(files)} image{'s' if len(files)>1 else ''}"+(' (paramètres inconnus)' if importing else '')
        if info:
            p,col,txt=info; pic=100*float(p['pic'].max())
            etat=txt if name=='noir' else f"{pic:.0f} % du max. : {txt.split(':')[0]}"
            base+='\n'+etat
        state.set(base)
        status.set(f'{name} : image disponible ; vérifier saturation et signal')
    except Exception as e: messagebox.showerror('Acquisition',str(e))
for name,desc in [('noir','Lumière bloquée'),('reference','Sans filtre'),('filtre','Avec filtre')]:
    c=panel(cards,name.upper(),desc); c.pack(side='left',fill='both',expand=True,padx=4)
    v=tk.Label(c,text='Aucune image',bg='#101015',fg=MUTED,height=3); v.pack(fill='x')
    st=tk.StringVar(value='Non acquis'); acq_states[name]=st
    tk.Label(c,textvariable=st,bg=PANEL,fg=TEXT).pack()
    r=tk.Frame(c,bg=PANEL); r.pack()
    button(r,'Acquérir',lambda n=name,w=v,t=st:acquire(n,w,t),True).pack(side='left')
    button(r,'Importer',lambda n=name,w=v,t=st:acquire(n,w,t,True)).pack(side='left')

# 2. CALIBRATION
cal = ttk.Frame(notebook)
notebook.add(cal, text='02   Calibration')
cal.grid_columnconfigure(0, weight=1)
cal.grid_columnconfigure(1, weight=2)
cal.grid_rowconfigure(0, weight=1)
left = panel(cal, 'RAIES LASER', 'N images par laser (5 ou 10 recommandé) et longueur d’onde connue.')
left.grid(row=0, column=0, sticky='nsew', padx=(0, 10), pady=12)
right = panel(cal, 'CALIBRATION', 'Images originales et correspondance pixels → nm')
right.grid(row=0, column=1, sticky='nsew', pady=12)
previews = tk.Frame(right, bg=PANEL)
previews.pack(fill='x', pady=(0, 8))
for _c in range(4): previews.grid_columnconfigure(_c, weight=1, uniform='prev')
plot = tk.Canvas(right, bg='#101015', height=230, highlightthickness=0)
plot.pack(fill='both', expand=True)
cal_state = tk.StringVar(value='État : non calibré')
equation = tk.StringVar(value='Équation : -   |   Incertitude : - nm')
range_var = tk.StringVar(value='Plage calibrée : - nm | Résidus : - | Modèle : à définir')
models_var = tk.StringVar(value='')
tk.Label(right, textvariable=equation, bg=PANEL, fg=TEXT, wraplength=500).pack(anchor='w', pady=5)
tk.Label(right, textvariable=cal_state, bg=PANEL, fg=RED, wraplength=500, justify='left').pack(anchor='w')
lasers = []
state = {'cal': None, 'res': None, 'notes': [], 'params': None}      # calibration courante, dernier résultat d'analyse, paramètres de traitement utilisés

def draw_calibration(event=None):
    """Courbe λ(x) ajustée, points laser avec barres d'incertitude et résidus."""
    plot.delete('all')
    w, h = plot.winfo_width(), plot.winfo_height()
    if w < 100 or h < 100: return
    cal_ = state['cal']; pts = cal_.points if cal_ else []
    strip = 52 if (cal_ and pts) else 0
    x0, x1, y0, y1 = 60, w-20, h-45-strip, 20
    plot.create_line(x0,y1,x0,y0,x1,y0,fill=MUTED,width=2)
    plot.create_text(12, (y0+y1)/2, text='λ (nm)', fill=TEXT, angle=90)
    plot.create_text((x0+x1)/2,h-12,text='Position x (pixels)',fill=TEXT)
    if cal_ is None:
        plot.create_text((x0+x1)/2,(y0+y1)/2,text='En attente des données de calibration',fill=MUTED,width=max(80,w-100))
        return
    lo, hi = 0.0, float(cal_.largeur_px)
    xx = np.linspace(lo, hi, 140); yy = cal_.lam_de_x(xx)
    low, high = float(np.nanmin(yy)), float(np.nanmax(yy))
    if pts: low, high = min(low, min(p['lam'] for p in pts)), max(high, max(p['lam'] for p in pts))
    pad = 0.05*(high-low) or 1.0; low, high = low-pad, high+pad
    def xy(x,y): return x0+(x-lo)/(hi-lo)*(x1-x0), y0-(y-low)/(high-low)*(y0-y1)
    for i in range(5):
        x=lo+(hi-lo)*i/4; y=low+(high-low)*i/4
        px,py=xy(x,y)
        plot.create_line(x0,py,x1,py,fill='#303039')
        plot.create_text(x0-7,py,text=f'{y:.0f}',anchor='e',fill=MUTED)
        plot.create_text(px,y0+12,text=f'{x:.0f}',fill=MUTED)
    plot.create_line([c for x,y in zip(xx,yy) for c in xy(x,y)],fill=TEXT,width=2)
    for p in pts:
        px,py=xy(p['x'],p['lam'])
        ex=abs(xy(p['x']+p.get('ux',0),0)[0]-px); ey=abs(xy(0,p['lam']+p.get('ulam',0))[1]-py)
        if ex>1.5: plot.create_line(px-ex,py,px+ex,py,fill=MUTED)
        if ey>1.5: plot.create_line(px,py-ey,px,py+ey,fill=MUTED)
        plot.create_oval(px-4,py-4,px+4,py+4,fill=RED,outline=TEXT)
    if strip:
        res=np.array([float(cal_.lam_de_x(p['x'])-p['lam']) for p in pts]); ul=np.array([p.get('ulam',0) for p in pts])
        rmax=max(0.5,float(np.max(np.abs(res)+ul))*1.1)
        ry1,ry0=y0+28,h-26; rm=(ry0+ry1)/2
        fyr=lambda r_: rm-r_/rmax*(ry0-ry1)/2
        plot.create_rectangle(x0,ry1,x1,ry0,outline='#303039'); plot.create_line(x0,rm,x1,rm,fill='#303039')
        plot.create_text(x0-7,ry1,text=f'+{rmax:.1f}',anchor='e',fill=MUTED,font=('Arial',8)); plot.create_text(x0-7,ry0,text=f'-{rmax:.1f}',anchor='e',fill=MUTED,font=('Arial',8))
        plot.create_text(x0-7,rm,text='nm',anchor='e',fill=TEXT,font=('Arial',8))
        for p,r_,u_ in zip(pts,res,ul):
            px=xy(p['x'],0)[0]
            if u_>0: plot.create_line(px,fyr(r_-u_),px,fyr(r_+u_),fill=MUTED)
            plot.create_oval(px-3,fyr(r_)-3,px+3,fyr(r_)+3,fill=RED,outline=TEXT)
        plot.create_text(x1-4,ry1+8,text='Résidus (calibration - laser)',anchor='e',fill=MUTED,font=('Arial',8))
plot.bind('<Configure>', draw_calibration)

laser_scroll=tk.Frame(left,bg=PANEL); laser_scroll.pack(fill='both',expand=True)
laser_canvas=tk.Canvas(laser_scroll,bg=PANEL,highlightthickness=0,width=315,height=260)
laser_bar=ttk.Scrollbar(laser_scroll,orient='vertical',command=laser_canvas.yview)
laser_bar.pack(side='right',fill='y'); laser_canvas.pack(side='left',fill='both',expand=True)
laser_canvas.configure(yscrollcommand=laser_bar.set)
laser_list=tk.Frame(laser_canvas,bg=PANEL)
laser_window=laser_canvas.create_window((0,0),window=laser_list,anchor='nw')
laser_list.bind('<Configure>',lambda e:laser_canvas.configure(scrollregion=laser_canvas.bbox('all')))
laser_canvas.bind('<Configure>',lambda e:laser_canvas.itemconfigure(laser_window,width=e.width))

_catalog={'data':None}
def catalog():
    """Lasers connus de lasers.csv : nom -> dict(lam0, u). Lecture unique."""
    if _catalog['data'] is None:
        try: need_spectro(); _catalog['data']=spectre_ref.lire_lasers()
        except Exception as e: _catalog['data']={}; status.set(f'Liste des lasers indisponible : {e}')
    return _catalog['data']

def update_laser_status(record):
    """Position inconnue avant calibration ; voyant de saturation de la première image."""
    info=None
    try:
        need_spectro()
        p=lecture.profil_image(sources(record['files'][:1])[0],current_roi())
        ind=saturation.indicateurs(p); col,txt=saturation.statut(ind)
        record['satlbl'].configure(text=f"{100*float(ind['pic_profil'].max()):.0f} % : {txt.split(':')[0]}",fg=VOYANT[col])
    except Exception as e: record['satlbl'].configure(text=f'saturation non évaluée',fg=MUTED)

def add_laser():
    """Ajoute une ligne de laser : λ, source (liste de lasers.csv), u(λ), et ses images (importées ou capturées)."""
    if len(lasers)>=12:
        messagebox.showinfo('Calibration','Douze lasers au maximum.'); return
    idx=len(lasers)+1
    row=tk.Frame(laser_list,bg=PANEL)
    row.pack(fill='x',pady=3)
    top=tk.Frame(row,bg=PANEL); top.pack(fill='x')
    tk.Label(top,text=f'Laser {idx} (nm)',bg=PANEL,fg=TEXT).pack(side='left')
    wave=tk.StringVar()
    entry=tk.Entry(top,textvariable=wave,bg=PANEL2,fg=TEXT,insertbackground=TEXT,width=10,relief='flat'); entry.pack(side='right',ipady=4)
    swatch=tk.Label(top,bg=PANEL2,width=3); swatch.pack(side='right',padx=5)
    def update_color(*args):
        try: swatch.configure(bg=spectral_color(float(wave.get().replace(',','.'))))
        except ValueError: swatch.configure(bg=PANEL2)
    wave.trace_add('write',update_color)
    meta=tk.Frame(row,bg=PANEL); meta.pack(fill='x',pady=2)
    tk.Label(meta,text='Source / modèle',bg=PANEL,fg=MUTED).pack(side='left')
    model=ttk.Combobox(meta,width=17,values=list(catalog())); model.pack(side='right')
    uncrow=tk.Frame(row,bg=PANEL); uncrow.pack(fill='x',pady=2)
    tk.Label(uncrow,text='Incertitude u(λ) (nm)',bg=PANEL,fg=MUTED).pack(side='left')
    uncertainty=tk.Entry(uncrow,width=10); uncertainty.pack(side='right')
    def fill_from_catalog(event=None):
        c=catalog().get(model.get().strip())
        if c:
            wave.set(f"{c['lam0']:.2f}"); uncertainty.delete(0,'end'); uncertainty.insert(0,f"{c['u']:.2f}")
    model.bind('<<ComboboxSelected>>',fill_from_catalog)
    card=tk.Frame(previews,bg=PANEL2); card.grid(row=(idx-1)//4,column=(idx-1)%4,sticky='nsew',padx=3,pady=3)
    preview=tk.Label(card,text=f'Laser {idx}\nAucune image',bg='#101015',fg=MUTED,height=5); preview.pack(fill='both',expand=True)
    pos=tk.StringVar(value='Position : - px')
    tk.Label(card,textvariable=pos,bg=PANEL2,fg=TEXT,font=('Arial',9),wraplength=120,justify='center').pack()
    satlbl=tk.Label(card,text='',bg=PANEL2,fg=MUTED,font=('Arial',8)); satlbl.pack()
    record={'entry':entry,'files':[],'path':None,'preview':preview,'position':pos,'model':model,'uncertainty':uncertainty,'wavelength_var':wave,'satlbl':satlbl,'settings':None,'index':idx}
    lasers.append(record)
    def after_images(files,settings):
        show_image(preview,files[0]['preview'],(125,80))
        record['files']=files; record['path']=files[0]['preview']; record['settings']=settings
        pos.set('Position : - px')
        cal_state.set(f"État : {len(files)} image{'s' if len(files)>1 else ''} pour le laser {idx}, calibration à effectuer")
        update_laser_status(record)
    def load():
        paths=filedialog.askopenfilenames(filetypes=[('Images','*.dng *.jpg *.jpeg *.png *.tif *.tiff *.bmp'),('Tous les fichiers','*')])
        if not paths: return
        try:
            files=[{'preview':p,'raw':p if p.lower().endswith('.dng') else None} for p in paths]
            after_images(files,None)
            status.set(f'{len(files)} image(s) du laser {idx} importée(s)')
        except Exception as exc:
            messagebox.showerror('Importation',f'Impossible de lire l’image : {exc}\nInstaller Pillow et rawpy si nécessaire.')
    actions=tk.Frame(row,bg=PANEL); actions.pack(fill='x',pady=3)
    button(actions,'Importer',load).pack(side='left',padx=(0,5))
    def capture_laser():
        try:
            d=read_settings()                       # N images = « Nombre d’images » des paramètres caméra
            files=capture_files(f'laser{idx}',d)
            after_images(files,d)
            if d['frames']<2: status.set(f'Laser {idx} : une seule image, l’incertitude de position sera moins bien estimée (5 ou 10 recommandé)')
        except Exception as e: messagebox.showerror('Laser',str(e))
    button(actions,'Capturer',capture_laser).pack(side='left')
    record['capture']=capture_laser; record['load']=load

def export_laser_inputs():
    try:
        data=[]
        for i,r in enumerate(lasers,1):
            nm=float(r['entry'].get().replace(',','.'))
            u=r['uncertainty'].get().strip().replace(',','.')
            u=float(u) if u else None
            if not 380 <= nm <= 750 or (u is not None and not 0 <= u < float('inf')):
                raise ValueError(f'Laser {i} : longueur d’onde ou incertitude invalide.')
            if not r['files']: raise ValueError(f'Laser {i} : image manquante.')
            data.append(dict(wavelength_nm=nm,uncertainty_nm=u,model=r['model'].get(),files=r['files'],settings=r.get('settings')))
        path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='lasers_reference.json',filetypes=[('JSON','*.json')])
        if path:
            Path(path).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
            status.set('Données des lasers exportées pour le module de calibration')
    except Exception as e: messagebox.showerror('Données laser',str(e))

GEOMETRIE=('mode','hflip','vflip')
def show_calibration(c, avert=(), tableau=''):
    state['cal']=c
    equation.set(f"Équation : {c.equation_texte()}   |   {c.incertitude_texte()}")
    range_var.set(c.plage_texte()); models_var.set(tableau)
    draw_calibration()

def run_calibration():
    """Mesure la position de chaque laser (spectro.calibration.point_laser), puis ajuste le meilleur modèle (calibrer)."""
    try:
        need_spectro()
        roi=current_roi(); pts=[]; rows=[]; geo=None
        for i,r in enumerate(lasers,1):
            txt=r['entry'].get().strip()
            if not txt and not r['files']: continue                  # ligne vide : ignorée
            try: lam=float(txt.replace(',','.'))
            except ValueError: raise ValueError(f'Laser {i} : longueur d’onde manquante ou invalide.')
            if not 380 <= lam <= 750: raise ValueError(f'Laser {i} : longueur d’onde hors de 380 à 750 nm.')
            if not r['files']: raise ValueError(f'Laser {i} : image manquante.')
            u=r['uncertainty'].get().strip().replace(',','.')
            if r['settings']:
                g=tuple(r['settings'][k] for k in GEOMETRIE)
                if geo is None: geo=g
                elif g!=geo: raise ValueError(f'Laser {i} : mode capteur ou miroir différent des autres lasers.')
            status.set(f'Position du laser {i} : lecture de {len(r["files"])} image(s)'); root.update_idletasks()
            pts.append(calibration.point_laser(sources(r['files']),lam,float(u) if u else None,nom=r['model'].get().strip() or f'Laser {i}',roi_y=roi)); rows.append(r)
        if not pts: raise ValueError('Aucun laser renseigné.')
        for r,p in zip(rows,pts):
            r['position'].set(f"Position : {p['x0']:.1f} ± {p['u_x0']:.1f} px ({p['n']} img)" + (' SATURÉ' if p['sature'] else '') + (' (incertitude élargie)' if p.get('elargie') else ''))
        out=calibration.calibrer(pts)
        c=out['calib']
        session.mkdir(parents=True,exist_ok=True); c.sauver(session/'calibration_spectro.json')
        show_calibration(c,out['avertissements'],calibration.tableau_modeles(out['comparaison'])+''.join('\n'+d['message'] for d in out['derives']))
        cal_state.set(f"État : calibré avec {len(c.points)} laser(s), modèle {c.nom}")
        status.set(f'Calibration terminée (copie dans {session / "calibration_spectro.json"})')
        if out['avertissements']: messagebox.showwarning('Calibration','\n'.join(dict.fromkeys(out['avertissements'])))
    except Exception as e:
        messagebox.showerror('Calibration',str(e)); status.set('Calibration impossible')

def save_calibration():
    """Enregistre la calibration courante en JSON (lisible par traitement_M4.py)."""
    if state['cal'] is None: messagebox.showinfo('Calibration','Aucune calibration à sauvegarder.'); return
    path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='calibration_M4.json',filetypes=[('JSON','*.json')])
    if path: state['cal'].sauver(path); status.set(f'Calibration sauvegardée : {path}')

def load_calibration():
    """Charge une calibration enregistrée."""
    try:
        need_spectro()
        path=filedialog.askopenfilename(filetypes=[('JSON','*.json'),('Tous les fichiers','*')])
        if not path: return
        c=calibration.CalibrationSpectro.charger(path)
        show_calibration(c)
        cal_state.set(f"État : calibration chargée ({c.nom}, {len(c.points)} point(s), image de {c.largeur_px} px de large)")
        status.set(f'Calibration chargée : {path}')
    except Exception as e: messagebox.showerror('Calibration',f'Fichier illisible : {e}')

tolerant=tk.BooleanVar(value=True)
def appliquer_mode(*_):
    if SPECTRO_ERREUR is None: CFG.MODE_TOLERANT=bool(tolerant.get())
tolerant.trace_add('write',appliquer_mode); appliquer_mode()
for _ in range(3): add_laser()
button(left,'+ Ajouter un laser',add_laser).pack(fill='x',pady=5)
tk.Checkbutton(left,text='Mode tolérant : accepter raies saturées, larges ou au bord (incertitude élargie) et flancs de filtre étalés',
               variable=tolerant,bg=PANEL,fg=TEXT,activebackground=PANEL,activeforeground=TEXT,selectcolor=PANEL2,
               wraplength=300,justify='left',anchor='w').pack(fill='x',pady=(2,4))
button(left,'Exporter les données laser',export_laser_inputs).pack(fill='x',pady=3)
button(left,'Lancer la calibration',run_calibration,accent=True).pack(fill='x',pady=5)
button(left,'Sauvegarder la calibration',save_calibration).pack(fill='x',pady=3)
button(left,'Charger une calibration',load_calibration).pack(fill='x',pady=3)
tk.Label(left,text='Test de dérive : ajouter de nouveau le même laser (même nom, même λ) après les autres.',bg=PANEL,fg=MUTED,wraplength=300,justify='left',font=('Arial',9)).pack(anchor='w',pady=(4,0))
tk.Label(right,textvariable=range_var,bg=PANEL,fg=MUTED,wraplength=520,justify='left').pack(anchor='w')
tk.Label(right,textvariable=models_var,bg=PANEL,fg=MUTED,font=('Courier',8),justify='left').pack(anchor='w')

# 3. ANALYSE
ana = ttk.Frame(notebook)
notebook.add(ana, text='03   Analyse')
ana.grid_columnconfigure(0, weight=1)
ana.grid_columnconfigure(1, weight=1)
ana.grid_rowconfigure(0, weight=1)
intensity = panel(ana, 'SPECTRE D’INTENSITÉ', 'I(x) avant calibration, I(λ) après calibration')
intensity.grid(row=0, column=0, sticky='nsew', padx=(0, 10), pady=12)
int_plot = tk.Canvas(intensity, bg='#101015', height=275, highlightthickness=1, highlightbackground='#35353D')
int_plot.pack(fill='both', expand=True, pady=(10, 0))
spectral_band(intensity)
trans = panel(ana, 'TRANSMISSION DU FILTRE', 'Transmission (%) en fonction de la longueur d’onde (nm)')
trans.grid(row=0, column=1, sticky='nsew', pady=12)
tr_plot = tk.Canvas(trans, bg='#101015', height=275, highlightthickness=1, highlightbackground='#35353D')
tr_plot.pack(fill='both', expand=True, pady=(10, 0))
spectral_band(trans)
results = panel(ana, 'LONGUEURS D’ONDE DE COUPURE', 'Résultats et incertitudes calculés par le module de traitement')
results.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(0, 12))
row = tk.Frame(results, bg=PANEL)
row.pack(fill='x', pady=(10, 0))
cut_vars = {k: tk.StringVar(value=v) for k, v in (('inf', 'Coupure inférieure : - ± - nm'), ('sup', 'Coupure supérieure : - ± - nm'), ('largeur', 'Largeur : - nm'))}
for k in ('inf', 'sup', 'largeur'):
    tk.Label(row, textvariable=cut_vars[k], bg=PANEL, fg=TEXT,
             font=('Arial', 11)).pack(side='left', padx=(0, 35))
options=tk.Frame(results,bg=PANEL); options.pack(fill='x',pady=5)
analysis_params={}
for key,label,default in [('type','Type','Inconnu'),('threshold','Seuil (% max.)','50'),('roi_y0','ROI y début','0'),('roi_y1','ROI y fin','')]:
    tk.Label(options,text=label,bg=PANEL,fg=TEXT).pack(side='left',padx=4)
    v=tk.StringVar(value=default); analysis_params[key]=v
    if key=='type': ttk.Combobox(options,textvariable=v,values=['Inconnu','Passe-bande','Passe-long','Passe-court'],state='readonly',width=12).pack(side='left')
    else: tk.Entry(options,textvariable=v,width=7).pack(side='left')
tk.Label(options,text='(ROI vide ou 0 : bande centrale 25 à 75 % de la hauteur)',bg=PANEL,fg=MUTED,font=('Arial',9)).pack(side='left',padx=8)
summary=tk.StringVar(value='Paramètres utilisés : en attente de l’analyse')
tk.Label(results,textvariable=summary,bg=PANEL,fg=MUTED,wraplength=950,justify='left').pack(anchor='w')

def fmt_reglages(s,n):
    """Réglages d'une acquisition, sur une ligne (affichés avec le spectre : exigence de l'interface)."""
    if not s: return f"{n} image{'s' if n>1 else ''}, réglages inconnus (image importée)"
    miroir=''.join(m for m,k in (('H','hflip'),('V','vflip')) if s[k]=='Oui') or 'aucun'
    return (f"{n} image{'s' if n>1 else ''}, exposition {s['exposure_us']} µs, gain {s['gain']:g}, balance R/B {s['awb_r']:g}/{s['awb_b']:g}, "
            f"mode {s['mode']}, miroir {miroir}, réduction de bruit {s['denoise']}, délai {s['timeout_ms']} ms")
def acquisition_summary():
    noms=(('reference','Sans filtre'),('filtre','Avec filtre'),('noir','Noir'))
    sr,sf=records.get('reference',{}).get('settings'),records.get('filtre',{}).get('settings')
    lignes=[]
    if 'reference' in records and 'filtre' in records and sr and sf and sr==sf:
        lignes.append('Sans filtre et avec filtre (mêmes réglages) : '+fmt_reglages(sr,len(records['reference']['files'])))
        noms=(('noir','Noir'),)
    for n,lab in noms:
        lignes.append(f"{lab} : "+(fmt_reglages(records[n]['settings'],len(records[n]['files'])) if n in records else 'non acquis'))
    return 'Acquisition | '+'\n            '.join(lignes)
def compose_summary():
    txt=acquisition_summary()
    r,p=state['res'],state['params']
    c=state['cal']
    txt+='\nCalibration | '+(f"modèle {c.nom}, {len(c.points)} laser(s), {c.incertitude_texte().lower()}, {c.plage_texte().split(' | ')[1].lower()}" if c else cal_state.get())
    if r is None: return txt+'\nTraitement | non exécuté ; paramètres proposés ci-dessus.'
    roi='bande centrale (25 à 75 % de la hauteur)' if p['roi'] is None else f"lignes {p['roi'][0]} à {p['roi'][1] or 'fin'}"
    lignes=[txt,f"Traitement | lecture {p['lecture']}, zone utile : {roi}, noir {'soustrait' if p['noir'] else 'non soustrait'}, type {p['type']}, "
                f"seuil {p['seuil']:g} %, lissage {CFG.LISSAGE} px, {CFG.N_MC} tirages Monte Carlo, dérive supposée {CFG.SIG_DERIVE_PX:g} px, mode {'tolérant' if CFG.MODE_TOLERANT else 'strict'}",
            traitement.textes(r)['resume']]+r['avertissements']+state['notes']
    return '\n'.join(lignes)
def refresh_analysis(event=None):
    summary.set(compose_summary())
notebook.bind('<<NotebookTabChanged>>',refresh_analysis)

def draw_intensity(event=None):
    """Graphique I(x) ou I(λ) : sans filtre (trait plein) et avec filtre (pointillés), canaux R, V, B."""
    r=state['res']
    if r is None: xy_plot(int_plot,[],message='Graphique du spectre\nEn attente du traitement'); return
    x=r['lam_nm'] if r['calibre'] else r['x']; o=np.argsort(x)
    ser=[dict(x=x[o],y=r['ref']['I'][o,c],color=CANAUX[c],width=1.5) for c in range(3)]+[dict(x=x[o],y=r['fil']['I'][o,c],color=CANAUX[c],width=1,dash=(4,3)) for c in range(3)]
    ymax=max((float(np.nanmax(s['y'])) for s in ser if np.isfinite(s['y']).any()),default=1.0)
    top=min(1.05,max(1.08*ymax,1e-3))                  # l'axe s'ajuste au maximum des courbes (1 = pleine échelle au plus)
    xy_plot(int_plot,ser,'Longueur d’onde (nm)' if r['calibre'] else 'Position x (pixels)','Intensité (u.a., 1 = pleine échelle)',ylim=(0,top),
            shades=[(x[o],r['ref']['sat'].any(axis=1)[o],'#2A2A33')],
            hlines=[dict(y=CFG.SEUIL_SAT,color=VOYANT['rouge'],label='saturation')] if CFG.SEUIL_SAT<=top else [],   # seuil tracé seulement s'il est dans l'axe
            legend=[('R',CANAUX[0],None),('V',CANAUX[1],None),('B',CANAUX[2],None),('sans filtre',TEXT,None),('avec filtre',TEXT,(4,3))])
def draw_transmission(event=None):
    """Graphique T(λ) avec bande d'incertitude, niveau de coupure et coupures (barre horizontale : ± 2 σ)."""
    r=state['res']
    if r is None: xy_plot(tr_plot,[],message='Graphique de transmission\nEn attente du traitement'); return
    x=r['lam_nm'] if r['calibre'] else r['x']; o=np.argsort(x); T=100*r['T'][o]; s=100*r['sigma_T'][o]
    vl=[]
    for c in r['coupures']:
        xv=c['lambda_nm'] if r['calibre'] else c['x_px']
        sg=c.get('sigma_nm',float('nan')) if r['calibre'] else 0
        vl.append(dict(x=xv,color=VOYANT['orange'],label=f"{xv:.1f} nm" if r['calibre'] else f"colonne {xv:.0f}",xerr=2*sg if np.isfinite(sg) and sg>0 else None,y=100*r['niveau']))
    top=max(105.0,1.1*100*r['plateau']) if np.isfinite(r['plateau']) else 105.0
    xy_plot(tr_plot,[dict(x=x[o],y=T,color=TEXT,width=1.5)],'Longueur d’onde (nm)' if r['calibre'] else 'Position x (pixels)','Transmission (%)',ylim=(-5,top),
            bands=[(x[o],T-s,T+s,'#34343D')],hlines=[dict(y=100*r['niveau'],color=MUTED,label=f"niveau de coupure ({r['seuil_pct']:.0f} %)")],vlines=vl,
            legend=[('transmission',TEXT,None),('bande ± 1 σ','#6A6A75',None),('coupure (barre horizontale : ± 2 σ)',VOYANT['orange'],None)])
int_plot.bind('<Configure>',draw_intensity); tr_plot.bind('<Configure>',draw_transmission)

def calculate():
    """Transmission et coupures : lit les images, applique spectro.traitement.analyser, met à jour textes et graphiques."""
    try:
        need_spectro()
        for n in ('reference','filtre'):
            if n not in records: raise ValueError(f'Acquisition « {n} » manquante (onglet 01).')
        roi=current_roi()
        seuil=num(analysis_params['threshold'].get(),float('nan'))
        if not 1<=seuil<=99: raise ValueError('Seuil : un nombre entre 1 et 99 (% de l’amplitude entre le fond et le plateau).')
        notes=[]
        sr,sf=records['reference']['settings'],records['filtre']['settings']
        if sr and sf:
            if tuple(sr[k] for k in GEOMETRIE)!=tuple(sf[k] for k in GEOMETRIE): raise ValueError('Mode capteur ou miroir différent entre les images sans filtre et avec filtre.')
            if (sr['exposure_us'],sr['gain'])!=(sf['exposure_us'],sf['gain']): notes.append('ATTENTION : exposition ou gain différents entre sans filtre et avec filtre, la transmission est faussée.')
        else: notes.append('Réglages inconnus (image importée) : cohérence sans filtre / avec filtre non vérifiée.')
        status.set('Lecture des images...'); root.update_idletasks()
        noir=None
        if 'noir' in records:
            sn=records['noir']['settings']
            if sn and sr and (sn['exposure_us'],sn['gain'])!=(sr['exposure_us'],sr['gain']): notes.append('Noir ignoré : exposition ou gain différents de la référence.')
            else:
                noir=lecture.charger_profil(sources(records['noir']['files']),roi)
                if noir['pic'].max()>CFG.SEUIL_NOIR_MAX: notes.append('Noir ignoré : il contient du signal (pic de '+f"{100*float(noir['pic'].max()):.0f} %)."); noir=None
        else: notes.append('Pas de noir : aucun fond soustrait.')
        try:
            ref=lecture.charger_profil(sources(records['reference']['files']),roi,noir)
            fil=lecture.charger_profil(sources(records['filtre']['files']),roi,noir)
        except ValueError as e:
            if noir is None: raise
            notes.append(f'Noir ignoré ({e}).'); ref=lecture.charger_profil(sources(records['reference']['files']),roi); fil=lecture.charger_profil(sources(records['filtre']['files']),roi)
        c=state['cal']
        if c is None:
            c=calibration.CalibrationSpectro.nominale(ref['largeur_px'])
            notes.append('Aucune calibration (onglet 02) : résultats en pixels.')
        elif c.largeur_px!=ref['largeur_px']:
            raise ValueError(f"La calibration a été faite sur des images de {c.largeur_px} px de large, ces images en font {ref['largeur_px']} (mode capteur différent).")
        status.set('Calcul de la transmission et des incertitudes...'); root.update_idletasks()
        res=traitement.analyser(ref,fil,c,analysis_params['type'].get(),seuil)
        res['calibre']=state['cal'] is not None
        state['params']=dict(lecture='DNG linéaire (niveau de noir retiré)' if ref['type']=='dng' else 'image 8 bits (JPEG ou PNG, gamma inversé)',roi=roi,noir=noir is not None,type=analysis_params['type'].get(),seuil=seuil)
        state['res'],state['notes']=res,notes
        t=traitement.textes(res)
        if res['calibre']:
            cut_vars['inf'].set('Coupure inférieure : '+t['inf']); cut_vars['sup'].set('Coupure supérieure : '+t['sup']); cut_vars['largeur'].set('Largeur : '+t['largeur'])
        else:
            b=res['bords']
            for k,nom in (('inf','Coupure inférieure'),('sup','Coupure supérieure')):
                cut_vars[k].set(f"{nom} : colonne {b[k]['x_px']:.0f} px (calibration requise)" if b[k] else f'{nom} : -')
            cut_vars['largeur'].set('Largeur : calibration requise')
        draw_intensity(); draw_transmission(); summary.set(compose_summary())
        status.set('Transmission calculée')
    except Exception as e:
        messagebox.showerror('Analyse',str(e)); status.set('Analyse impossible')

def _plain(o):
    if isinstance(o,dict): return {k:_plain(v) for k,v in o.items()}
    if isinstance(o,(list,tuple)): return [_plain(v) for v in o]
    if isinstance(o,(np.floating,np.integer)): return o.item()
    if isinstance(o,float) and not math.isfinite(o): return None
    return o
def export_results():
    """Écrit le spectre de transmission (CSV) et les coupures, réglages et fichiers utilisés (JSON)."""
    r=state['res']
    if r is None: messagebox.showinfo('Exporter','Calculer la transmission avant d’exporter.'); return
    try:
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='transmission.csv',filetypes=[('CSV','*.csv')])
        if not path: return
        traitement.exporter_csv(r,path)
        info=dict(coupures=r['coupures'],bords={k:v for k,v in r['bords'].items()},niveau=r['niveau'],plateau=r['plateau'],fond=r['fond'],seuil_pct=r['seuil_pct'],
                  calibre=r['calibre'],calibration=dict(modele=r['calib'].nom,largeur_px=r['calib'].largeur_px,parametres=r['calib'].p.tolist()),
                  avertissements=r['avertissements']+state['notes'],acquisitions={n:{'files':v['files'],'settings':v['settings']} for n,v in records.items()})
        Path(path).with_suffix('.json').write_text(json.dumps(_plain(info),indent=2,ensure_ascii=False),encoding='utf-8')
        status.set(f'Résultats exportés : {path} et {Path(path).with_suffix(".json").name}')
    except Exception as e: messagebox.showerror('Exporter',str(e))

buttons = tk.Frame(results, bg=PANEL)
buttons.pack(fill='x', pady=(15, 0))
button(buttons, 'Calculer la transmission', calculate, accent=True).pack(side='left', padx=(0, 10))
button(buttons, 'Exporter les résultats', export_results).pack(side='left')

footer = tk.Frame(root, bg=BG, padx=22, pady=9)
footer.pack(fill='x')
tk.Label(footer, textvariable=status, bg=BG, fg=MUTED,
         font=('Arial', 10)).pack(anchor='w')
root.protocol('WM_DELETE_WINDOW',lambda:(stop_preview(),root.destroy()))
if SPECTRO_ERREUR is not None:
    status.set(f'Modules de calcul indisponibles : {SPECTRO_ERREUR}. Installer : pip install numpy scipy rawpy pillow')
if __name__ == '__main__':
    root.mainloop()
