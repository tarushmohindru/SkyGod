"""A small window for the tests. It prints each event, and its position at the start."""
import tkinter as tk

root = tk.Tk()
root.geometry("600x300+100+100")
entry = tk.Entry(root, font=("", 18))
entry.pack(pady=20)
label = tk.Label(root, text="", font=("", 24))


def pressed():
    print("clicked", flush=True)
    root.after(250, lambda: (label.config(text="SAVED", bg="green"), label.pack(fill="both", expand=True)))


button = tk.Button(root, text="Save", font=("", 18), command=pressed)
button.pack()
root.bind("<Control-s>", lambda e: print("ctrl-s", flush=True))
entry.bind("<Return>", lambda e: print("entry", entry.get(), flush=True))
root.update()
entry.focus_force()
for name, w in (("entry", entry), ("button", button)):
    x, y = w.winfo_rootx(), w.winfo_rooty()
    print("at", name, x, y, x + w.winfo_width(), y + w.winfo_height(), flush=True)
print("ready", flush=True)
root.mainloop()
