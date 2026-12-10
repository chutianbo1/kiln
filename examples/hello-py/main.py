"""hello-py 的入口脚本。Kiln 会用它生成 deb / exe。"""

import tkinter as tk

WIDTH, HEIGHT = 900, 600


def main() -> None:
    root = tk.Tk()
    root.title("hello-py")
    root.geometry(f"{WIDTH}x{HEIGHT}")
    root.configure(bg="#0b1020")

    tk.Label(
        root, text="hello-py", fg="#e5e7eb", bg="#0b1020",
        font=("Helvetica", 22, "bold"),
    ).pack(pady=(60, 10))
    tk.Label(
        root, text="由 Kiln 打包的示例程序", fg="#9aa4b2", bg="#0b1020",
        font=("Helvetica", 12),
    ).pack()
    tk.Button(root, text="关闭", command=root.destroy, relief="flat").pack(pady=40)

    root.mainloop()


if __name__ == "__main__":
    main()
