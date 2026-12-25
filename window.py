"""Desktop UI. Only the main thread touches Tk."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from threading import Thread
from queue import Queue, Empty
from pathlib import Path
import webbrowser


def launch(generate, reexport, default_folder, output):
    win=tk.Tk()
    win.title('Тесты для Moodle')
    win.configure(bg='#f3f6f7')
    win.option_add('*Font','{Segoe UI} 11')
    style=ttk.Style()
    style.theme_use('clam')
    style.configure('.',font=('Segoe UI',11))
    style.configure('TButton',padding=(13,8),background='#e4ecee',foreground='#173649',borderwidth=0)
    style.map('TButton',background=[('active','#d1e3e4')])
    style.configure('Go.TButton',foreground='white',background='#05675f',font=('Segoe UI',11,'bold'))
    style.map('Go.TButton',background=[('disabled','#779b9b'),('active','#054f4c')])
    style.configure('TEntry',padding=7)
    style.configure('TSpinbox',padding=7)
    style.configure('TCombobox',padding=7)
    style.configure('TProgressbar',background='#09786d',troughcolor='#e2eaec')
    root=tk.Frame(win,bg='#f3f6f7',padx=28,pady=24)
    root.pack(fill='both',expand=True)
    root.columnconfigure(0,weight=1)
    def label(t,r,col=0,span=2,size=11,bold=False,color='#153549',gap=(12,4)):
        l=tk.Label(root,text=t,bg='#f3f6f7',fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'),
                   anchor='w',justify='left',wraplength=650)
        l.grid(row=r,column=col,columnspan=span,sticky='ew',pady=gap)
        return l
    label('Тесты для Moodle',0,size=21,bold=True,gap=(0,0))
    label('1. Автор составляет вопросы.    2. Редактор проверяет ключи и создаёт XML.',1,
          size=10,color='#486574',gap=(2,10))
    folder=tk.StringVar(value=str(default_folder))
    category=tk.StringVar(value='Машинное обучение')
    count=tk.StringVar(value='15')
    def choose_folder():
        path=filedialog.askdirectory(initialdir=folder.get(),title='Папка с лекциями')
        if path:
            folder.set(path)
            category.set(Path(path).name)
    label('Папка с лекциями DOCX и PPTX',2,bold=True)
    entry=ttk.Entry(root,textvariable=folder,width=56)
    entry.grid(row=3,column=0,sticky='ew',padx=(0,12))
    entry.xview_moveto(1)
    ttk.Button(root,text='Выбрать…',command=choose_folder).grid(row=3,column=1,sticky='ew')
    label('Категория в Moodle',4,span=1,bold=True)
    label('Вопросов',4,col=1,span=1,bold=True)
    ttk.Entry(root,textvariable=category).grid(row=5,column=0,sticky='ew',padx=(0,12))
    ttk.Spinbox(root,from_=3,to=60,textvariable=count,width=10).grid(row=5,column=1,sticky='ew')
    label('Режим работы',6,bold=True)
    modes=ttk.Combobox(root,state='readonly',values=['Автономно  ·  по определениям и фрагментам текста',
                                                       'Два ИИ-агента  ·  Codex CLI'])
    modes.current(0)
    modes.grid(row=7,column=0,columnspan=2,sticky='ew')
    hint=label('',8,size=10,color='#486574',gap=(6,10))
    def describe(event=None):
        hint.config(text=('Без интернета. Программа создаёт задания по шаблонам. Проверьте формулировки и варианты ответов перед импортом.'
                   if modes.current()==0 else 'Текст лекций и черновик будут отправлены в Codex. Нужны вход в Codex CLI и интернет. Генерация может занять несколько минут.'))
    modes.bind('<<ComboboxSelected>>',describe)
    describe()
    actions=tk.Frame(root,bg=root['bg'])
    actions.grid(row=9,column=0,columnspan=2,sticky='ew',pady=6)
    bar=ttk.Progressbar(root,mode='indeterminate',length=500)
    bar.grid(row=10,column=0,columnspan=2,sticky='ew',pady=(10,0))
    status=label('Выберите папку или запустите пример на трёх лекциях.',11,color='#08645e',gap=(8,12))
    results=tk.Frame(root,bg=root['bg'])
    results.grid(row=12,column=0,columnspan=2,sticky='ew')
    current=output.parent/'Пример'
    def show(name):
        webbrowser.open((current/name).resolve().as_uri())
    preview=ttk.Button(results,text='Пример с ответами',command=lambda:show('Проверка.html'))
    preview.pack(side='left')
    browse=ttk.Button(results,text='Папка с XML',command=lambda:show(''))
    browse.pack(side='left',padx=10)
    queue=Queue()
    def poll():
        nonlocal current
        try:
            while True:
                kind,data=queue.get_nowait()
                if kind=='progress':
                    status.config(text=data)
                    continue
                bar.stop()
                start.config(state='normal')
                rebuild.config(state='normal')
                if kind=='error':
                    status.config(text='Тест не создан. Проверьте настройки и материалы.')
                    messagebox.showerror('Не удалось собрать тест',data)
                else:
                    current,bank=data
                    preview.config(text='Проверить ответы')
                    status.config(text=f"Готово заданий — {len(bank['questions'])}. Для импорта выберите Moodle.xml.")
                    if bank['warnings']:
                        messagebox.showwarning('Обратите внимание','\n'.join(bank['warnings']))
                preview.config(state='normal' if (current/'Проверка.html').exists() else 'disabled')
                browse.config(state=preview.cget('state'))
                return
        except Empty:
            win.after(160,poll)
    def run(again=False):
        if again:
            path=filedialog.askopenfilename(title='Откройте исправленный Банк.json',initialdir=current,
                                             filetypes=[('Банк вопросов','*.json')])
            if not path:
                return
            if Path(path).name!='Банк.json':
                messagebox.showerror('Неверный файл','Выберите Банк.json в папке результата.')
                return
        else:
            if not count.get().isdecimal() or not folder.get().strip():
                messagebox.showerror('Проверьте параметры','Нужны папка лекций и целое число заданий.')
                return
            args=(Path(folder.get()),output,category.get(),int(count.get()),'codex' if modes.current()==1 else 'local')
        def worker():
            try:
                info=reexport(path) if again else generate(*args,progress=lambda s:queue.put(('progress',s)))
                queue.put(('done',info))
            except Exception as e:
                queue.put(('error',str(e)))
        for btn in (start,rebuild,preview,browse):
            btn.config(state='disabled')
        bar.start(15)
        Thread(target=worker,daemon=True).start()
        win.after(120,poll)
    start=ttk.Button(actions,text='Создать тест',style='Go.TButton',command=run)
    start.pack(side='left')
    rebuild=ttk.Button(actions,text='Обновить XML из Банк.json',command=lambda:run(True))
    rebuild.pack(side='left',padx=10)
    win.update_idletasks()
    win.minsize(win.winfo_reqwidth(),win.winfo_reqheight())
    win.mainloop()

