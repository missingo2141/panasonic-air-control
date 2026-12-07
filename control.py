"""Personal Windows Comfort Cloud controller. No embedded credentials."""
import asyncio
import json
import logging
import math
from datetime import datetime
import os
from pathlib import Path
import sys
import threading
import concurrent.futures
import webbrowser
from version import VERSION, RELEASE_REPOSITORY
import updater
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import aiohttp
import keyring
from aio_panasonic_comfort_cloud import ApiClient, constants
from aio_panasonic_comfort_cloud.exceptions import MFARequiredError

logging.getLogger('aio_panasonic_comfort_cloud').setLevel(logging.CRITICAL)
SERVICE = 'PanasonicPCControl'
DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / SERVICE
CONFIG = DATA / 'settings.json'

# Apply each additional control separately: this preserves unrelated settings and
# avoids combining both swing axes with the library's shared fanAutoMode field.
EXTRA_FIELDS = {
    'vertical': ('Up / down swing', 'AirSwingUD', 'set_vertical_swing'),
    'horizontal': ('Left / right swing', 'AirSwingLR', 'set_horizontal_swing'),
    'eco': ('Normal / Quiet / Powerful', 'EcoMode', 'set_eco_mode'),
    'nanoe': ('nanoe air purification', 'NanoeMode', 'set_nanoe_mode'),
    'econavi': ('ECONAVI', 'EcoNaviMode', 'set_eco_navi_mode'),
    'eco_function': ('ECO function', 'EcoFunctionMode', 'set_eco_function_mode'),
    'cleaning': ('Inside cleaning', 'InsideCleaningMode', 'set_inside_cleaning_mode'),
}
PARAM_FIELDS = dict(vertical='vertical_swing_mode', horizontal='horizontal_swing_mode',
                    eco='eco_mode', nanoe='nanoe_mode', econavi='eco_navi_mode',
                    eco_function='eco_function_mode', cleaning='inside_cleaning')

def enum_name(value):
    return getattr(value, 'name', str(value) if value is not None else 'Unavailable')

def temperature_text(value):
    try:
        number = float(value)
        if not math.isfinite(number) or number == constants.INVALID_TEMPERATURE:
            return 'Not reported'
        return f'{number:g}°C'
    except (TypeError, ValueError):
        return 'Not reported'

def device_options(device):
    f, p = device.features, device.parameters
    modes = [name for name in ('Auto','Cool','Heat','Dry','Fan')
             if getattr(f, name.lower() + '_mode', False)]
    # Keep a currently reported mode usable even if older adapters omit its flag.
    current = enum_name(p.mode)
    if current in ('Auto','Cool','Heat','Dry','Fan') and current not in modes:
        modes.append(current)
    vertical = []
    if f.auto_swing_ud:
        vertical = ['Auto','Up','UpMid','Mid','DownMid','Down']
        if device.info.is_cac and f.fan_direction_mode == 0:
            vertical = []
        elif device.info.is_cac:
            vertical = ['Swing'] if f.fan_direction_mode == 5 else []
    nanoe = []
    if device.has_nanoe:
        nanoe = ['Off','On']
        current = enum_name(p.nanoe_mode)
        if current in ('ModeG','All'):
            nanoe.append(current)
    return dict(mode=modes, fan=[v.name for v in device.supported_fan_speeds],
        vertical=vertical,
        horizontal=[v.name for v in constants.AirSwingLR if v.name != 'Unavailable'] if device.has_horizontal_swing else [],
        eco=[v.name for v in device.supported_eco_modes] if len(device.supported_eco_modes)>1 else [],
        nanoe=nanoe, econavi=['Off','On'] if device.has_eco_navi else [],
        eco_function=['Off','On'] if device.has_eco_function else [],
        cleaning=['Off','On'] if device.has_inside_cleaning else [])

def snapshot(device):
    p = device.parameters
    extra = {key: enum_name(getattr(p, field, None)) for key,field in PARAM_FIELDS.items()}
    extra['cleaning'] = 'On' if p.inside_cleaning == 1 else 'Off'
    features = device.features
    additional = []
    for attr, label in [('has_zones','Zone controls'),('has_iauto_x','iAUTO-X')]:
        if getattr(device,attr,False): additional.append(label)
    if features.power_consumption_flag: additional.append('Energy reporting')
    return dict(power=enum_name(p.power), mode=enum_name(p.mode), temp=p.target_temperature,
        inside=p.inside_temperature, outside=p.outside_temperature, fan=enum_name(p.fan_speed),
        model=device.info.model or 'Not reported by Comfort Cloud', name=device.info.name,
        options=device_options(device), extra=extra, additional=additional,
        updated=datetime.now().strftime('%H:%M:%S'))

def temperature_color(value):
    if temperature_text(value)=='Not reported': return '#64748b'
    t=float(value)
    return '#1d4ed8' if t<20 else '#087f5b' if t<26 else '#b45309' if t<30 else '#b42318'

def front_state(data):
    neutral=('#475569','#e2e8f0')
    if not data:
        return dict(power=('NOT CONNECTED',*neutral),mode=('Mode —',*neutral),
            fan=('Fan —','#475569','#edf2f7'),fan_level=0,fan_color='#cbd5e1',
            powerful=('Powerful: —\nConnect to check',*neutral),quiet=('Quiet: —\nConnect to check',*neutral))
    on=data['power']=='On'
    result=dict(power=('POWER ON','#ffffff','#087f5b') if on else ('POWER OFF',*neutral))
    colors={'Cool':('#1d4ed8','#dbeafe'),'Heat':('#9a3412','#ffedd5'),
            'Dry':('#7e22ce','#f3e8ff'),'Fan':('#047857','#d1fae5'),'Auto':neutral}
    result['mode']=(data['mode'],*colors.get(data['mode'],neutral))
    level={'Low':1,'LowMid':2,'Mid':3,'HighMid':4,'High':5}.get(data['fan'],0) if on else 0
    color='#087f5b' if level<=2 else '#a16207' if level==3 else '#c2410c'
    if data['fan']=='Auto': color='#1d4ed8'
    friendly={'LowMid':'Low–medium','Mid':'Medium','HighMid':'Medium–high'}.get(data['fan'],data['fan'])
    result.update(fan=(('Fan: '+friendly) if on else 'Fan: stopped',color if on else '#64748b','#edf2f7'),fan_level=level,fan_color=color)
    for key,mode,active in [('powerful','Powerful',('#9a3412','#ffedd5')),('quiet','Quiet',('#1d4ed8','#dbeafe'))]:
        supported=mode in data['options'].get('eco',[])
        enabled=on and data['extra']['eco']==mode
        if not supported: text=mode+': unavailable\nSupport not reported'
        elif not on: text=mode+': OFF\nUnit is off'
        elif enabled: text=mode+': ON\nClick to switch OFF'
        else: text=mode+': OFF\nClick to switch ON'
        result[key]=(text,*(active if enabled else neutral))
    return result

class Backend:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.session = self.client = None
        self.devices = []
    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)
    async def login(self, email, password, otp=None):
        if otp is None:
            self.devices = []
            if self.session:
                await self.session.close()
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60))
            self.client = ApiClient(email, password, self.session, auto_power_on=False)
        await self.client.start_session(otp_code=otp)
        self.devices = list(self.client.get_devices())
        if not self.devices:
            raise ValueError('No supported air conditioners found on this account.')
        return self.devices
    async def operate(self, device_id, action, settings=None):
        info = next(d for d in self.devices if d.id == device_id)
        device = await self.client.get_device(info)
        if action != 'refresh':
            builder = self.client.new_change_request(device)
            if action in ('on', 'off'):
                builder.set_power_mode(constants.Power.On if action == 'on' else constants.Power.Off)
            else:
                if device.parameters.power != constants.Power.On:
                    raise ValueError('Turn the air conditioner on before applying settings.')
                options = device_options(device)
                if action in ('powerful','quiet'):
                    if not isinstance(settings,bool):
                        raise ValueError('Expected an On/Off choice.')
                    mode = 'Powerful' if action == 'powerful' else 'Quiet'
                    if mode not in options['eco']:
                        raise ValueError('This unit does not report support for '+mode+'.')
                    if settings:
                        builder.set_eco_mode(constants.EcoMode[mode])
                    elif device.parameters.eco_mode == constants.EcoMode[mode]:
                        builder.set_eco_mode(constants.EcoMode.Auto)
                elif action == 'settings':
                    mode, temp, fan = settings
                    if mode not in options['mode']:
                        raise ValueError('That operating mode is not reported as supported.')
                    if not math.isfinite(float(temp)) or not 16 <= float(temp) <= 30:
                        raise ValueError('Enter a temperature between 16 and 30°C.')
                    builder.set_hvac_mode(constants.OperationMode[mode])
                    builder.set_target_temperature(float(temp))
                    if options['fan']:
                        if fan not in options['fan']:
                            raise ValueError('That fan speed is not supported in the current mode. Apply the mode first, then refresh.')
                        builder.set_fan_speed(constants.FanSpeed[fan])
                elif action in EXTRA_FIELDS:
                    if settings not in options[action]:
                        raise ValueError('That option is not reported as supported by this unit.')
                    _, enum_name, setter = EXTRA_FIELDS[action]
                    getattr(builder, setter)(getattr(constants, enum_name)[settings])
                else:
                    raise ValueError('Unknown control action.')
            if builder.has_changes:
                await self.client.set_device_raw(device, builder.build())
            await asyncio.sleep(2)
            device = await self.client.get_device(info)
        return snapshot(device)
    async def close(self):
        if self.session:
            await self.session.close()

class App:
    def __init__(self, root):
        self.root, self.backend = root, Backend()
        try:
            self.config = json.loads(CONFIG.read_text())
        except (OSError, ValueError):
            self.config = {}
        self.quick = 'on' if '--on' in sys.argv else 'off' if '--off' in sys.argv else None
        self.future = None
        self.last_data = None
        self.account_window = None
        root.title('Panasonic | Air Control '+VERSION)
        root.geometry('720x760'); root.minsize(680, 740)
        root.configure(bg='#edf2f7')
        style = ttk.Style(); style.theme_use('clam')
        style.configure('TButton', padding=5)
        style.configure('Small.TButton', padding=3)
        style.configure('TFrame', background='#edf2f7')
        style.configure('TLabel', background='#edf2f7', foreground='#172b4d', font=('Segoe UI',10))
        style.configure('TLabelFrame', background='#edf2f7')
        style.configure('TLabelFrame.Label', background='#edf2f7', foreground='#334155')
        body = ttk.Frame(root,padding=12); body.pack(fill='both',expand=True)
        header = ttk.Frame(body); header.pack(fill='x')
        ttk.Label(header, text='AIR CONTROL', font=('Segoe UI', 20, 'bold')).pack(side='left')
        self.account_button = ttk.Button(header, text='Account ▾', command=self.open_account)
        self.account_button.pack(side='right')
        ttk.Button(header,text='Updates',command=self.open_updates).pack(side='right',padx=5)
        ttk.Label(body,text='Panasonic Comfort Cloud • v'+VERSION,font=('Segoe UI',9)).pack(anchor='w')
        self.update_window=None
        self.update_executor=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.update_task=None
        self.update_release=None
        self.account_window = tk.Toplevel(root)
        self.account_window.title('Panasonic account')
        self.account_window.geometry('480x280'); self.account_window.transient(root)
        self.account_window.protocol('WM_DELETE_WINDOW', self.account_window.withdraw)
        self.account_window.withdraw()
        login = ttk.Frame(self.account_window, padding=18); login.pack(fill='both', expand=True)
        ttk.Label(login, text='Email address').pack(anchor='w')
        self.email = tk.StringVar(value=self.config.get('email',''))
        self.password = tk.StringVar()
        self.remember = tk.BooleanVar(value=False)
        try:
            saved = keyring.get_password(SERVICE, self.email.get()) if self.email.get() else None
            if saved:
                self.password.set(saved); self.remember.set(True)
        except Exception:
            pass
        ttk.Entry(login, textvariable=self.email).pack(fill='x', pady=3)
        ttk.Label(login, text='Password').pack(anchor='w')
        ttk.Entry(login, textvariable=self.password, show='*').pack(fill='x', pady=3)
        ttk.Checkbutton(login, text='Remember password in Windows Credential Manager', variable=self.remember).pack(anchor='w')
        self.connect = ttk.Button(login, text='Connect', command=self.login); self.connect.pack(fill='x', pady=4)
        ttk.Button(login, text='Hide account panel', command=self.account_window.withdraw).pack(fill='x')
        self.unit = ttk.Combobox(body, state='disabled'); self.unit.pack(fill='x', pady=(8,3))
        self.unit.bind('<<ComboboxSelected>>', self.select)
        self.model_text = tk.StringVar(value='Model: connect to read device details')
        ttk.Label(body, textvariable=self.model_text, wraplength=600).pack(anchor='w', pady=(0,6))
        summary = ttk.Frame(body); summary.pack(fill='x',pady=(0,6))
        self.power_badge = tk.Label(summary,text='NOT CONNECTED',bg='#e2e8f0',fg='#475569',font=('Segoe UI',12,'bold'),padx=12,pady=7)
        self.power_badge.pack(side='left',padx=(0,8))
        self.mode_badge = tk.Label(summary,text='Mode —',bg='#e2e8f0',fg='#475569',font=('Segoe UI',11,'bold'),padx=12,pady=7)
        self.mode_badge.pack(side='left')
        self.fan_label = tk.Label(summary,text='Fan —',bg='#edf2f7',fg='#475569',font=('Segoe UI',11,'bold'))
        self.fan_label.pack(side='right')
        self.fan_bars=[]
        for i in range(5):
            bar=tk.Label(summary,text=' ',width=1,bg='#cbd5e1',font=('Segoe UI',11))
            bar.pack(side='right',padx=1); self.fan_bars.insert(0,bar)
        cards = ttk.Frame(body); cards.pack(fill='x')
        self.temps = {}
        self.temp_labels = {}
        for col, (key, title) in enumerate([('outside','OUTDOOR'),('inside','INDOOR'),('temp','TARGET')]):
            cards.columnconfigure(col, weight=1, uniform='temp')
            card = ttk.LabelFrame(cards, text=title, padding=7)
            card.grid(row=0,column=col,sticky='nsew',padx=3)
            self.temps[key] = tk.StringVar(value='—')
            label=tk.Label(card,textvariable=self.temps[key],font=('Segoe UI',22,'bold'),bg='#edf2f7',fg='#334155')
            label.pack(); self.temp_labels[key]=label
        ttk.Label(body,text='Outdoor = sensor reading reported by the AC, when available.',wraplength=600).pack(anchor='w',pady=(3,7))
        row = ttk.Frame(body); row.pack(fill='x')
        self.controls=[]
        for text, action, color in [('Turn ON','on','#087f5b'),('Turn OFF','off','#b42318'),('Refresh','refresh','#2456a6')]:
            b=tk.Button(row,text=text,command=lambda a=action:self.run(a),state='disabled',
                bg=color,fg='white',activebackground=color,activeforeground='white',disabledforeground='#d5dce5',
                font=('Segoe UI',11,'bold'),relief='flat',padx=8,pady=7,cursor='hand2')
            b.pack(side='left',expand=True,fill='x',padx=3); self.controls.append(b)
            if action=='refresh': self.refresh_button=b
        boosts = ttk.Frame(body); boosts.pack(fill='x',pady=(7,3))
        self.boost_buttons={}
        for key, title in [('powerful','Powerful'),('quiet','Quiet')]:
            b=tk.Button(boosts,text=title+' —',state='disabled',relief='flat',bg='#e2e8f0',fg='#475569',
                disabledforeground='#64748b',font=('Segoe UI',12,'bold'),padx=8,pady=7,cursor='hand2',
                command=lambda k=key:self.set_boost(k))
            b.pack(side='left',expand=True,fill='x',padx=3); self.boost_buttons[key]=b
        ttk.Label(body,text='Powerful = extra output • Quiet = quieter operation. Choose one at a time.',wraplength=650).pack(anchor='w',pady=(5,0))
        tabs=ttk.Notebook(body); self.tabs=tabs; tabs.pack(fill='both',expand=True,pady=7)
        tabs.configure(height=190)
        basic=ttk.Frame(tabs,padding=10); extras=ttk.Frame(tabs,padding=8); care=ttk.Frame(tabs,padding=8); details=ttk.Frame(tabs,padding=10)
        tabs.add(basic,text='Temperature & fan'); tabs.add(extras,text='Swing & nanoe'); tabs.add(care,text='ECO & cleaning'); tabs.add(details,text='Device details')
        self.mode=tk.StringVar(value='Cool'); self.temp=tk.StringVar(value='23'); self.fan=tk.StringVar(value='Auto')
        self.basic_boxes=[]
        for col,label,var in [(0,'Mode',self.mode),(2,'Fan speed',self.fan)]:
            ttk.Label(basic,text=label).grid(row=0,column=col,sticky='w')
            widget=ttk.Combobox(basic,textvariable=var,width=15,state='disabled')
            widget.grid(row=1,column=col,padx=5,pady=8)
            self.basic_boxes.append(widget)
            if col==2: self.fanbox=widget
            else: self.modebox=widget
        ttk.Label(basic,text='Target °C').grid(row=0,column=1,sticky='w')
        ttk.Spinbox(basic,from_=16,to=30,increment=0.5,textvariable=self.temp,width=9).grid(row=1,column=1)
        b=ttk.Button(basic,text='Apply temperature, mode & fan',command=lambda:self.run('settings'),state='disabled')
        b.grid(row=2,column=0,columnspan=3,sticky='ew',pady=12); self.controls.append(b)
        ttk.Label(basic,text='Turn the unit on before applying settings.\nThe coloured badges show reported status; Apply sends your selected settings.',wraplength=540).grid(row=3,column=0,columnspan=3,sticky='w')
        self.extra_vars={}; self.extra_boxes={}; self.extra_buttons={}
        extra_items=[(key,value) for key,value in EXTRA_FIELDS.items() if key != 'eco']
        for index,(key,(label,_,_)) in enumerate(extra_items):
            row=index%3; panel=extras if index<3 else care
            ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',padx=3,pady=3)
            var=tk.StringVar(value='Not reported'); self.extra_vars[key]=var
            box=ttk.Combobox(panel,textvariable=var,width=16,state='disabled')
            box.grid(row=row,column=1,padx=4,pady=3); self.extra_boxes[key]=box
            b=ttk.Button(panel,text='Apply',style='Small.TButton',state='disabled',command=lambda k=key:self.run(k))
            b.grid(row=row,column=2,padx=3,pady=3); self.extra_buttons[key]=b
        for panel in (extras,care):
            ttk.Label(panel,text='Disabled = support not reported. Each Apply changes only that row.',wraplength=580).grid(row=3,column=0,columnspan=3,sticky='w',pady=8)
        self.detail_text=tk.StringVar(value='Connect and select a unit to see model and capabilities.')
        ttk.Label(details,textvariable=self.detail_text,wraplength=620,justify='left',font=('Segoe UI',9)).pack(anchor='w')
        self.status=tk.StringVar(value='Open Account to connect.')
        self.status_label=ttk.Label(body,textvariable=self.status,wraplength=610,font=('Segoe UI',9))
        self.status_label.pack(anchor='w')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.paint_front()
        self.fit_content()
        if self.password.get(): root.after(200,self.login)
        else: root.after(200,self.open_account)
    def fit_content(self):
        self.root.update_idletasks()
        requested=max(self.root.nametowidget(tab).winfo_reqheight() for tab in self.tabs.tabs())
        self.tabs.configure(height=max(170,requested))
        self.root.update_idletasks()
        width=max(680,self.root.winfo_reqwidth())
        height=max(700,self.root.winfo_reqheight())
        self.root.minsize(width,height)
        self.root.geometry(f'{max(720,width,self.root.winfo_width())}x{max(740,height,self.root.winfo_height())}')
    def open_updates(self):
        if self.update_window and self.update_window.winfo_exists():
            self.update_window.deiconify(); self.update_window.lift(); return
        self.update_window=tk.Toplevel(self.root)
        w=self.update_window; w.title('Air Control updates'); w.geometry('570x460'); w.transient(self.root)
        w.protocol('WM_DELETE_WINDOW',w.withdraw)
        panel=ttk.Frame(w,padding=16); panel.pack(fill='both',expand=True)
        ttk.Label(panel,text='Installed version: '+VERSION,font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(panel,text='Public GitHub repository (owner/repository)').pack(anchor='w',pady=(12,2))
        self.update_repo=tk.StringVar(value=RELEASE_REPOSITORY or self.config.get('update_repository',''))
        self.repo_entry=ttk.Entry(panel,textvariable=self.update_repo); self.repo_entry.pack(fill='x')
        self.update_message=tk.StringVar(value='Check for a published Windows release.')
        ttk.Label(panel,textvariable=self.update_message,wraplength=530).pack(anchor='w',pady=12)
        self.check_button=ttk.Button(panel,text='Check for updates',command=self.check_updates); self.check_button.pack(fill='x')
        self.install_button=ttk.Button(panel,text='Download, install & restart',state='disabled',command=self.install_update); self.install_button.pack(fill='x',pady=6)
        ttk.Label(panel,text='Updates come from this repository. Credentials remain in Windows Credential Manager.\nIn-app installation is available in the packaged Windows .exe.',wraplength=530).pack(anchor='w',pady=8)
    def update_background(self,operation,callback):
        if self.update_task: return
        self.check_button.configure(state='disabled'); self.install_button.configure(state='disabled'); self.repo_entry.configure(state='disabled')
        self.update_task=self.update_executor.submit(operation)
        def poll():
            if not self.update_task.done(): self.root.after(150,poll); return
            future=self.update_task; self.update_task=None
            self.check_button.configure(state='normal'); self.repo_entry.configure(state='normal')
            try: callback(future.result())
            except updater.UpdateError as exc: self.update_message.set(str(exc))
            except Exception: self.update_message.set('Update failed. Check internet access and retry. The installed app was not replaced.')
        self.root.after(150,poll)
    def check_updates(self):
        try: repo=updater.validate_repository(self.update_repo.get())
        except updater.UpdateError as exc: self.update_message.set(str(exc)); return
        if RELEASE_REPOSITORY and repo!=RELEASE_REPOSITORY:
            self.update_message.set('This build uses its own release repository: '+RELEASE_REPOSITORY)
            self.update_repo.set(RELEASE_REPOSITORY); return
        if not RELEASE_REPOSITORY and repo!=self.config.get('update_repository'):
            if not messagebox.askyesno('Update repository','Use '+repo+' as the source of executable app updates?',parent=self.update_window): return
        self.config['update_repository']=repo; self.save(); self.update_release=None
        self.update_message.set('Checking GitHub Releases…')
        def checked(release):
            self.update_release=release
            if not release: self.update_message.set('You are up to date (v'+VERSION+').'); return
            self.update_message.set('Version '+release.version+' is available.\n'+release.notes[:350])
            self.install_button.configure(state='normal' if sys.platform=='win32' and getattr(sys,'frozen',False) else 'disabled')
            if not getattr(sys,'frozen',False): self.update_message.set(self.update_message.get()+'\nRun the packaged Windows application to install updates here.')
        self.update_background(lambda:updater.check_release(repo,VERSION),checked)
    def install_update(self):
        if not self.update_release or self.update_task: return
        if self.future:
            messagebox.showinfo('Please wait','Wait for the current AC command to finish.',parent=self.update_window); return
        release=self.update_release
        if not messagebox.askyesno('Install update','Download v'+release.version+', close Air Control, install and restart?',parent=self.update_window): return
        self.update_message.set('Downloading and checking SHA-256…')
        def staged(result):
            payload,expected=result
            updater.launch_installer(payload,expected)
            self.close()
        self.update_background(lambda:updater.stage_release(release,DATA),staged)
    def open_account(self):
        self.account_window.deiconify(); self.account_window.lift()
    def set_boost(self,key):
        if self.future or not self.last_data: return
        mode='Powerful' if key=='powerful' else 'Quiet'
        desired = self.last_data['extra']['eco'] != mode
        info=self.backend.devices[self.unit.current()]
        self.dispatch(self.backend.operate(info.id,key,desired),self.show)
    def paint_front(self,data=None):
        if data is None:
            for var in self.temps.values(): var.set('—')
        presentation=front_state(data)
        for widget,key in [(self.power_badge,'power'),(self.mode_badge,'mode'),(self.fan_label,'fan')]:
            text,color,bg=presentation[key]
            widget.configure(text=text,fg=color,bg=bg)
        for index,bar in enumerate(self.fan_bars):
            bar.configure(bg=presentation['fan_color'] if index<presentation['fan_level'] else '#cbd5e1')
        for key,b in self.boost_buttons.items():
            text,color,bg=presentation[key]
            b.configure(text=text,fg=color,bg=bg,activebackground=bg,activeforeground=color)
        for key,label in self.temp_labels.items():
            label.configure(fg=temperature_color(data.get(key) if data else None))
    def save(self):
        DATA.mkdir(parents=True,exist_ok=True)
        CONFIG.write_text(json.dumps(self.config,indent=2))
    def busy(self, value):
        self.connect.configure(state='disabled' if value else 'normal')
        self.unit.configure(state='disabled' if value or not self.backend.devices else 'readonly')
        ready = not value and bool(self.backend.devices) and self.last_data is not None
        for b in self.controls:
            b.configure(state='normal' if ready or (b is self.refresh_button and not value and self.backend.devices) else 'disabled')
        options = self.last_data['options'] if self.last_data else {}
        for key, box in [('mode',self.modebox),('fan',self.fanbox)]:
            box.configure(state='readonly' if ready and options.get(key) else 'disabled')
        for key,b in self.boost_buttons.items():
            mode='Powerful' if key=='powerful' else 'Quiet'
            enabled=ready and self.last_data['power']=='On' and mode in options.get('eco',[])
            b.configure(state='normal' if enabled else 'disabled')
        for key,box in self.extra_boxes.items():
            enabled = ready and bool(options.get(key))
            box.configure(state='readonly' if enabled else 'disabled')
            self.extra_buttons[key].configure(state='normal' if enabled else 'disabled')
    def dispatch(self,coro,callback):
        if self.future: return
        self.busy(True); self.status.set('Updating from Panasonic… Please wait.')
        self.power_badge.configure(text='UPDATING…',bg='#fef3c7',fg='#854d0e')
        self.future=self.backend.submit(asyncio.wait_for(coro,timeout=90))
        def poll():
            if not self.future.done():
                self.root.after(100,poll); return
            f=self.future; self.future=None; self.busy(False)
            try: callback(f.result())
            except MFARequiredError:
                code=simpledialog.askstring('Panasonic verification','Enter your current two-factor code:',parent=self.root)
                if code: self.login(code)
                else:
                    self.paint_front(); self.busy(False)
                    self.status.set('Sign-in cancelled. Open Account to try again.')
            except Exception as exc:
                # Do not expose backend errors that may contain tokens or account data.
                name=type(exc).__name__
                hint=str(exc) if isinstance(exc,ValueError) else 'Check your login and internet connection. Open the iOS app to check for account prompts or updated terms.'
                if isinstance(exc,ValueError):
                    self.paint_front(self.last_data); self.busy(False)
                else:
                    self.last_data=None; self.paint_front(); self.busy(False)
                    self.power_badge.configure(text='CHECK CONNECTION',bg='#fef3c7',fg='#854d0e')
                self.status.set(f'{name}: {hint}')
                messagebox.showerror('Panasonic',self.status.get())
        self.root.after(100,poll)
    def login(self,otp=None):
        if self.future: return
        self.last_data = None
        self.paint_front()
        email=self.email.get().strip(); password=self.password.get()
        if not email or not password:
            messagebox.showinfo('Sign in','Enter your Panasonic email and password.'); return
        self.dispatch(self.backend.login(email,password,otp), self.connected)
    def connected(self,devices):
        self.account_window.withdraw()
        self.config['email']=self.email.get().strip()
        try:
            if self.remember.get(): keyring.set_password(SERVICE,self.config['email'],self.password.get())
            else:
                if keyring.get_password(SERVICE,self.config['email']): keyring.delete_password(SERVICE,self.config['email'])
        except Exception:
            messagebox.showwarning('Password storage','Windows could not update the saved password. You can still use this session.')
        self.unit['values']=[f'{d.group} / {d.name}' for d in devices]
        index=next((i for i,d in enumerate(devices) if d.id==self.config.get('device')),0)
        known=any(d.id==self.config.get('device') for d in devices)
        self.unit.current(index); self.save()
        if self.quick and known:
            action=self.quick; self.quick=None; self.run(action)
        else:
            self.quick=None; self.select()
    def select(self,event=None):
        if self.future: return
        self.last_data = None
        self.paint_front()
        self.detail_text.set('Reading selected device…')
        for var in self.temps.values(): var.set('—')
        info=self.backend.devices[self.unit.current()]
        self.model_text.set(f'Model: {info.model or "Not reported by Comfort Cloud"}')
        self.config['device']=info.id; self.save(); self.run('refresh')
    def run(self,action):
        if self.future or self.unit.current()<0: return
        info=self.backend.devices[self.unit.current()]
        if action=='settings':
            try:
                if not 16<=float(self.temp.get())<=30: raise ValueError()
            except ValueError:
                messagebox.showerror('Temperature','Enter a temperature between 16 and 30°C.'); return
        settings = self.extra_vars[action].get() if action in EXTRA_FIELDS else (self.mode.get(),self.temp.get(),self.fan.get())
        self.dispatch(self.backend.operate(info.id,action,settings),self.show)
    def show(self,data):
        self.last_data = data
        self.paint_front(data)
        self.mode.set(data['mode']); self.temp.set(str(data['temp'])); self.fan.set(data['fan'])
        self.modebox['values']=data['options']['mode']; self.fanbox['values']=data['options']['fan']
        self.model_text.set(f"{data['name']}  •  Model: {data['model']}")
        for key,var in self.temps.items():
            var.set(temperature_text(data[key]))
        for key,box in self.extra_boxes.items():
            choices=data['options'][key]; box['values']=choices
            current=data['extra'][key]
            self.extra_vars[key].set(current if choices else 'Not reported')
        supported=[label for key,(label,_,_) in EXTRA_FIELDS.items() if data['options'][key]]
        self.detail_text.set(f"Unit: {data['name']}\nCloud model: {data['model']}\n\nAvailable: " +
            (', '.join(supported) or 'Standard controls only.') +
            ('\nAdditional reported features: '+', '.join(data['additional']) if data['additional'] else '') +
            '\n\nThe model may identify the Wi-Fi adapter. Missing sensors show Not reported.')
        self.status.set(f"{data['power'].upper()}  •  {data['mode']}  •  Fan {data['fan']}  •  Read at {data['updated']}\nCloud readings can lag. Use Refresh for the latest reported values.")
        self.busy(False)
        self.fit_content()
    def close(self):
        if self.future: self.future.cancel()
        try: self.backend.submit(self.backend.close()).result(timeout=3)
        except Exception: pass
        self.update_executor.shutdown(wait=False,cancel_futures=True)
        self.root.destroy()

def main():
    if '--self-test' in sys.argv:
        assert updater.validate_repository('owner/repository')=='owner/repository'
        print('Air Control '+VERSION+' import/self-test passed')
        return
    lock=None
    if sys.platform=='win32':
        import msvcrt
        DATA.mkdir(parents=True,exist_ok=True)
        lock=(DATA/'app.lock').open('a+b')
        lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            root=tk.Tk(); root.withdraw()
            messagebox.showinfo('Air Control','Air Control is already running. Open its existing window.')
            root.destroy(); lock.close(); return
    try:
        root=tk.Tk(); App(root); root.mainloop()
    finally:
        if lock: lock.close()

if __name__=='__main__': main()
