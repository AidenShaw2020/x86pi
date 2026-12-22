"""X86Pi wizard widgets adapted from Fenix86 Builder 1.3.2 (GPL-3.0)."""
import tkinter as tk
from tkinter import ttk

def confirm(parent,title,body,action,safe='Cancel',detail='',warning='',active=None):
    """Keep the safe action focused. Closing the window never confirms."""
    label,base,card,fg,accent,font=parent.builder_theme
    win=tk.Toplevel(parent)
    win.withdraw()
    win.title(label+'  |  '+title)
    win.transient(parent)
    win.configure(bg=base)
    style_caption(win,base,fg)
    win.resizable(False,False)
    result=False
    def accept():
        nonlocal result
        result=not active or active()
        win.destroy()
    def line(text,color,size=10,bold=False,surface=None):
        box=tk.Label(win,text=text,fg=color,bg=surface or base,anchor='w',justify='left',
                     wraplength=452,font=(font,size,'bold' if bold else 'normal'),
                     padx=12 if surface else 0,pady=10 if surface else 0)
        box.pack(fill='x',padx=24,pady=(0,12))
    tk.Frame(win,bg=accent,height=3).pack(fill='x',pady=(0,20))
    line(title,fg,16,True)
    if detail:line(detail,fg,surface=card)
    line(body,fg)
    if warning:line(warning,'#ff968b',10,True)
    row=tk.Frame(win,bg=base,width=472,height=42)
    row.pack(fill='x',padx=24,pady=(6,22))
    row.pack_propagate(False)
    def button(text,cmd,bg,color):
        b=tk.Button(row,text=text,command=cmd,font=(font,10,'bold'),relief='flat',
                    bg=bg,fg=color,activebackground=fg,activeforeground=base,
                    highlightthickness=1,highlightcolor=fg,highlightbackground=base,
                    padx=16,pady=7,bd=0,cursor='hand2')
        b.bind('<Return>',lambda e:b.invoke())
        return b
    keep=button(safe,win.destroy,card,fg)
    keep.pack(side='left')
    button(action,accept,accent,base).pack(side='right')
    win.bind('<Escape>',lambda _:win.destroy())
    win.update_idletasks()
    x=parent.winfo_rootx()+(parent.winfo_width()-win.winfo_reqwidth())//2
    y=parent.winfo_rooty()+(parent.winfo_height()-win.winfo_reqheight())//2
    win.geometry(f'+{x}+{y}')
    win.deiconify()
    win.wait_visibility()
    win.grab_set()
    keep.focus_set()
    def check():
        if not active():win.destroy()
        else:win.after(120,check)
    if active:win.after(120,check)
    parent.wait_window(win)
    return result

def style_caption(window, background, foreground):
    """Style this native caption only. Respect high contrast and older desktops."""
    import sys
    if sys.platform!='win32':return
    import ctypes as c
    class HighContrast(c.Structure):
        _fields_=[('size',c.c_uint32),('flags',c.c_uint32),('scheme',c.c_void_p)]
    def apply():
        contrast=HighContrast()
        contrast.size=c.sizeof(contrast)
        user=c.windll.user32
        if not user.SystemParametersInfoW(0x42,contrast.size,c.byref(contrast),0) or contrast.flags&1:
            return
        user.GetAncestor.restype=c.c_void_p
        hwnd=user.GetAncestor(c.c_void_p(window.winfo_id()),2)
        if not hwnd:return
        def put(attr,value):
            color=c.c_uint32(value)
            return c.windll.dwmapi.DwmSetWindowAttribute(c.c_void_p(hwnd),attr,c.byref(color),4)
        def rgb(text):
            return sum(int(text[1+2*i:3+2*i],16)<<(8*i) for i in range(3))
        if put(20,1)!=0:put(19,1)
        if sys.getwindowsversion().build>=22000:
            put(35,rgb(background))
            put(36,rgb(foreground))
            put(34,rgb(background))
    def mapped(event):
        if event.widget is window:
            window.after_idle(apply)
    window.bind('<Map>',mapped,add='+')

class Meter(tk.Canvas):
    def __init__(self,parent,track,accent):
        super().__init__(parent,bg=track,height=9,highlightthickness=0,bd=0)
        self.fill=self.create_rectangle(0,0,0,0,fill=accent,outline='')
        self.timer=None
        self.step=0
        self.value=0
        self.bind('<Configure>',lambda _:self.paint())
        self.bind('<Destroy>',lambda _:self.stop())
    def paint(self):
        w=self.winfo_width()
        if self.timer is None:
            x,y=0,w*self.value/100
        else:
            x=(w*.78)*abs((self.step%100)-50)/50
            y=x+w*.22
        self.coords(self.fill,x,0,y,9)
    def start(self):
        self.step+=1
        self.timer=self.after(30,self.start)
        self.paint()
    def stop(self):
        if self.timer is not None:self.after_cancel(self.timer)
        self.timer=None
    def set(self,value):
        self.stop()
        self.value=value
        self.paint()

def style_log(log,track,thumb,accent):
    # Use a canvas so Windows visual styles cannot override the palette.
    log.vbar.pack_forget()
    rail=tk.Canvas(log.frame,width=12,bg=track,bd=0,highlightthickness=0)
    rail.pack(side='right',fill='y',before=str(log._w))
    handle=rail.create_rectangle(0,0,0,0,fill=thumb,outline='')
    def paint(first,last):
        h=max(1,rail.winfo_height())
        length=min(h,max(22,h*(float(last)-float(first))))
        top=(h-length)*float(first)/max(.000001,1-float(last)+float(first))
        rail.coords(handle,2,top,10,top+length)
    def click(event):
        _,y,_,end=rail.coords(handle)
        rail.offset=None
        if y<=event.y<=end:rail.offset=event.y-y
        else:log.yview_scroll(-1 if event.y<y else 1,'pages')
    def drag(event):
        if getattr(rail,'offset',None) is None:return
        _,y,_,end=rail.coords(handle)
        first,last=log.yview()
        log.yview_moveto((event.y-rail.offset)*(1-last+first)/max(1,rail.winfo_height()-end+y))
    rail.bind('<Configure>',lambda _:paint(*log.yview()))
    rail.bind('<ButtonPress-1>',click)
    rail.bind('<B1-Motion>',drag)
    rail.bind('<Enter>',lambda _:rail.itemconfigure(handle,fill=accent))
    rail.bind('<Leave>',lambda _:rail.itemconfigure(handle,fill=thumb))
    rail.bind('<MouseWheel>',lambda e:log.yview_scroll(-3 if e.delta>0 else 3,'units'))
    for button,direction in [(4,-3),(5,3)]:
        rail.bind('<Button-'+str(button)+'>',lambda _,d=direction:log.yview_scroll(d,'units'))
    log.configure(yscrollcommand=paint)

def style_fields(root,bg,card,fg,accent,muted):
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('TCombobox',padding=5,arrowsize=15,background=card,fieldbackground=bg,
        foreground=fg,bordercolor=card,lightcolor=card,darkcolor=card,arrowcolor=accent,
        selectbackground=accent,selectforeground=bg)
    style.map('TCombobox',fieldbackground=[('disabled',card),('readonly',bg)],
        foreground=[('disabled',muted),('readonly',fg)],
        bordercolor=[('focus',accent),('active',accent)],
        background=[('active',card),('readonly',card)],
        selectbackground=[('disabled',card),('focus',accent),('!focus',bg)],
        selectforeground=[('disabled',muted),('focus',bg),('!focus',fg)])
    for key,value in [('background',bg),('foreground',fg),('selectBackground',accent),
                      ('selectForeground',bg),('highlightThickness',0),('borderWidth',0)]:
        root.option_add('*TCombobox*Listbox.'+key,value)
    style.configure('Vertical.TScrollbar',troughcolor=bg,background=card,
        arrowcolor=accent,bordercolor=bg,lightcolor=card,darkcolor=card)
    style.map('Vertical.TScrollbar',background=[('active',accent)])
