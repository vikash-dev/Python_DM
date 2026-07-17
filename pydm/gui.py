import os
import sys
import time
import datetime
import threading
from urllib.parse import urlparse
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from pydm.core import DownloadManager, DownloadJob

# Set general CustomTkinter theme
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

def format_size(bytes_val):
    if bytes_val is None or bytes_val <= 0:
        return "Unknown"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.2f} PB"

def format_speed(bytes_per_sec):
    if bytes_per_sec is None or bytes_per_sec <= 0:
        return "0 B/s"
    for unit in ['B/s', 'KB/s', 'MB/s', 'GB/s']:
        if bytes_per_sec < 1024.0:
            return f"{bytes_per_sec:.2f} {unit}"
        bytes_per_sec /= 1024.0
    return f"{bytes_per_sec:.2f} PB/s"

def format_eta(seconds):
    if seconds is None or seconds < 0:
        return "Unknown"
    if seconds == 0:
        return "Finished"
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m {seconds % 60}s"
    hours = minutes // 60
    return f"{hours}h {minutes % 60}m"


class AddDownloadDialog(ctk.CTkToplevel):
    """Modal dialog to configure and start a new download."""
    def __init__(self, parent, default_save_dir, default_connections):
        super().__init__(parent)
        self.title("Add New Download")
        self.geometry("600x320")
        self.resizable(False, False)
        
        # Keep modal on top
        self.transient(parent)
        self.grab_set()
        self.focus()
        
        self.default_save_dir = default_save_dir
        self.default_connections = default_connections
        self.result = None  # Will contain (url, filename, save_dir, connections)
        
        self.setup_ui()

    def setup_ui(self):
        # Configure layout grids
        self.grid_columnconfigure(1, weight=1)
        
        # Title Label
        title = ctk.CTkLabel(self, text="New Download Configuration", font=ctk.CTkFont(size=18, weight="bold"))
        title.grid(row=0, column=0, columnspan=3, pady=(20, 15), padx=20, sticky="w")
        
        # URL field
        lbl_url = ctk.CTkLabel(self, text="URL Address:")
        lbl_url.grid(row=1, column=0, padx=20, pady=10, sticky="w")
        self.ent_url = ctk.CTkEntry(self, placeholder_text="Paste direct download URL here...")
        self.ent_url.grid(row=1, column=1, columnspan=2, padx=(0, 20), pady=10, sticky="ew")
        self.ent_url.bind("<KeyRelease>", self.auto_extract_filename)
        self.ent_url.bind("<FocusOut>", self.auto_extract_filename)
        
        # Rename field
        lbl_name = ctk.CTkLabel(self, text="Save As Name:")
        lbl_name.grid(row=2, column=0, padx=20, pady=10, sticky="w")
        self.ent_name = ctk.CTkEntry(self, placeholder_text="Filename (auto-extracted from URL)")
        self.ent_name.grid(row=2, column=1, columnspan=2, padx=(0, 20), pady=10, sticky="ew")
        
        # Save folder
        lbl_dir = ctk.CTkLabel(self, text="Save Folder:")
        lbl_dir.grid(row=3, column=0, padx=20, pady=10, sticky="w")
        self.lbl_folder_path = ctk.CTkLabel(self, text=self.default_save_dir, text_color="#1f538d", anchor="w")
        self.lbl_folder_path.grid(row=3, column=1, padx=(0, 10), pady=10, sticky="ew")
        self.btn_browse = ctk.CTkButton(self, text="Browse", width=80, command=self.browse_folder)
        self.btn_browse.grid(row=3, column=2, padx=(0, 20), pady=10, sticky="e")
        
        # Connections count dropdown
        lbl_conn = ctk.CTkLabel(self, text="Connections:")
        lbl_conn.grid(row=4, column=0, padx=20, pady=10, sticky="w")
        self.opt_conn = ctk.CTkOptionMenu(self, values=["1", "2", "4", "8", "16", "32"], width=100)
        self.opt_conn.set(str(self.default_connections))
        self.opt_conn.grid(row=4, column=1, padx=(0, 20), pady=10, sticky="w")
        
        # Action Buttons
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=5, column=0, columnspan=3, pady=(15, 10), padx=20, sticky="e")
        
        self.btn_cancel = ctk.CTkButton(btn_frame, text="Cancel", fg_color="transparent", border_width=1, width=100, command=self.destroy)
        self.btn_cancel.pack(side="left", padx=5)
        
        self.btn_ok = ctk.CTkButton(btn_frame, text="Download Now", width=120, command=self.submit)
        self.btn_ok.pack(side="left", padx=5)

    def browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.lbl_folder_path.cget("text"), title="Select Save Folder")
        if selected:
            self.lbl_folder_path.configure(text=selected)

    def auto_extract_filename(self, event=None):
        url = self.ent_url.get().strip()
        if url:
            try:
                path = urlparse(url).path
                filename = os.path.basename(path)
                # Only insert if field is empty or matching placeholder
                if filename and not self.ent_name.get():
                    self.ent_name.delete(0, tk.END)
                    self.ent_name.insert(0, filename)
            except Exception:
                pass

    def submit(self):
        url = self.ent_url.get().strip()
        filename = self.ent_name.get().strip()
        save_dir = self.lbl_folder_path.cget("text")
        connections = int(self.opt_conn.get())
        
        if not url:
            messagebox.showerror("Validation Error", "Please input a valid URL.")
            return
            
        if not filename:
            try:
                path = urlparse(url).path
                filename = os.path.basename(path)
            except Exception:
                filename = ""
            if not filename:
                filename = "download_file_" + str(int(time.time()))
        
        self.result = (url, filename, save_dir, connections)
        self.destroy()


class SettingsDialog(ctk.CTkToplevel):
    """Modal dialog to modify global Download Manager settings."""
    def __init__(self, parent, manager):
        super().__init__(parent)
        self.title("Settings Configuration")
        self.geometry("580x350")
        self.resizable(False, False)
        
        # Keep modal on top
        self.transient(parent)
        self.grab_set()
        self.focus()
        
        self.manager = manager
        self.setup_ui()

    def setup_ui(self):
        self.grid_columnconfigure(1, weight=1)
        
        # Title Label
        title = ctk.CTkLabel(self, text="Global Application Settings", font=ctk.CTkFont(size=18, weight="bold"))
        title.grid(row=0, column=0, columnspan=3, pady=(20, 15), padx=20, sticky="w")
        
        # Save Dir
        lbl_dir = ctk.CTkLabel(self, text="Default Save Folder:")
        lbl_dir.grid(row=1, column=0, padx=20, pady=10, sticky="w")
        self.lbl_folder_path = ctk.CTkLabel(self, text=self.manager.settings["default_save_dir"], text_color="#1f538d", anchor="w")
        self.lbl_folder_path.grid(row=1, column=1, padx=(0, 10), pady=10, sticky="ew")
        self.btn_browse = ctk.CTkButton(self, text="Browse", width=80, command=self.browse_folder)
        self.btn_browse.grid(row=1, column=2, padx=(0, 20), pady=10, sticky="e")
        
        # Connections
        lbl_conn = ctk.CTkLabel(self, text="Default Connections:")
        lbl_conn.grid(row=2, column=0, padx=20, pady=10, sticky="w")
        self.opt_conn = ctk.CTkOptionMenu(self, values=["1", "2", "4", "8", "16", "32"], width=100)
        self.opt_conn.set(str(self.manager.settings["default_connections"]))
        self.opt_conn.grid(row=2, column=1, padx=(0, 20), pady=10, sticky="w")
        
        # Speed Limiter
        lbl_speed = ctk.CTkLabel(self, text="Speed Limiter (KB/s):")
        lbl_speed.grid(row=3, column=0, padx=20, pady=10, sticky="w")
        
        self.ent_speed = ctk.CTkEntry(self, placeholder_text="0 for unlimited", width=120)
        self.ent_speed.grid(row=3, column=1, padx=(0, 20), pady=10, sticky="w")
        limit_val = self.manager.settings["speed_limit_kb"]
        self.ent_speed.insert(0, str(limit_val) if limit_val > 0 else "0")
        
        # Overwrite behavior
        lbl_over = ctk.CTkLabel(self, text="File Overwrite Mode:")
        lbl_over.grid(row=4, column=0, padx=20, pady=10, sticky="w")
        self.opt_over = ctk.CTkOptionMenu(self, values=["rename", "overwrite"], width=120)
        self.opt_over.set(self.manager.settings["overwrite_behavior"])
        self.opt_over.grid(row=4, column=1, padx=(0, 20), pady=10, sticky="w")

        # Action Buttons
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=5, column=0, columnspan=3, pady=(25, 10), padx=20, sticky="e")
        
        self.btn_cancel = ctk.CTkButton(btn_frame, text="Cancel", fg_color="transparent", border_width=1, width=100, command=self.destroy)
        self.btn_cancel.pack(side="left", padx=5)
        
        self.btn_save = ctk.CTkButton(btn_frame, text="Save Settings", width=120, command=self.save_settings)
        self.btn_save.pack(side="left", padx=5)

    def browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.lbl_folder_path.cget("text"), title="Select Default Folder")
        if selected:
            self.lbl_folder_path.configure(text=selected)

    def save_settings(self):
        save_dir = self.lbl_folder_path.cget("text")
        connections = int(self.opt_conn.get())
        overwrite = self.opt_over.get()
        
        try:
            speed_val = int(self.ent_speed.get().strip())
            if speed_val < 0:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Validation Error", "Speed limit must be a positive integer (0 for unlimited).")
            return
            
        self.manager.update_settings(
            default_save_dir=save_dir,
            default_connections=connections,
            speed_limit_kb=speed_val,
            overwrite_behavior=overwrite
        )
        self.destroy()


class PyDMGUI(ctk.CTk):
    """The main Dashboard Window for PyDM."""
    def __init__(self):
        super().__init__()
        self.title("PyDM - Python Download Manager")
        self.geometry("900x600")
        self.minsize(800, 500)
        
        self.manager = DownloadManager()
        
        # Cache list of active thread visualizers
        self.active_bar_widgets = []
        self.selected_job_id = None
        
        self.setup_ui()
        
        # Start GUI polling update loop
        self.refresh_loop()
        
        # Sync closing protocol to cleanly stop monitor
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def setup_ui(self):
        # Configure layout grid (1 Column, Multi-Rows)
        self.grid_rowconfigure(1, weight=4)  # Main Table row
        self.grid_rowconfigure(2, weight=1)  # Thread Progress Monitor row
        self.grid_columnconfigure(0, weight=1)

        # --- ROW 0: Toolbar Frame ---
        toolbar_frame = ctk.CTkFrame(self, height=50)
        toolbar_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=5)
        
        self.btn_add = ctk.CTkButton(toolbar_frame, text="➕ Add URL", width=110, command=self.open_add_dialog)
        self.btn_add.pack(side="left", padx=8, pady=8)
        
        self.btn_resume = ctk.CTkButton(toolbar_frame, text="▶️ Resume", width=100, fg_color="#2b712b", hover_color="#1d551d", command=self.resume_selected)
        self.btn_resume.pack(side="left", padx=5, pady=8)
        
        self.btn_pause = ctk.CTkButton(toolbar_frame, text="⏸️ Pause", width=100, fg_color="#c48a10", hover_color="#9e6d0a", command=self.pause_selected)
        self.btn_pause.pack(side="left", padx=5, pady=8)
        
        self.btn_delete = ctk.CTkButton(toolbar_frame, text="❌ Remove", width=100, fg_color="#a83232", hover_color="#7a2020", command=self.remove_selected)
        self.btn_delete.pack(side="left", padx=5, pady=8)
        
        self.btn_settings = ctk.CTkButton(toolbar_frame, text="⚙️ Settings", width=100, fg_color="#4f5b66", hover_color="#3c464f", command=self.open_settings_dialog)
        self.btn_settings.pack(side="right", padx=8, pady=8)

        # --- ROW 1: Main Downloads List Table (ttk.Treeview styled for dark mode) ---
        table_container = ctk.CTkFrame(self)
        table_container.grid(row=1, column=0, sticky="nsew", padx=10, pady=5)
        table_container.grid_rowconfigure(0, weight=1)
        table_container.grid_columnconfigure(0, weight=1)

        # Setup custom style map for ttk Treeview
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", 
                        background="#1e242b", 
                        foreground="#dce4ee", 
                        fieldbackground="#1e242b",
                        rowheight=28, 
                        borderwidth=0,
                        font=("Segoe UI", 10))
        style.map("Treeview", 
                  background=[("selected", "#1f538d")], 
                  foreground=[("selected", "#ffffff")])
                  
        style.configure("Treeview.Heading", 
                        background="#11161b", 
                        foreground="#dce4ee", 
                        relief="flat", 
                        font=("Segoe UI", 10, "bold"),
                        padding=5)
        style.map("Treeview.Heading", 
                  background=[("active", "#192129")],
                  foreground=[("active", "#ffffff")])

        # Define columns
        cols = ("Name", "Size", "Status", "Progress", "Speed", "ETA", "Added At")
        self.tree = ttk.Treeview(table_container, columns=cols, show="headings", selectmode="browse")
        
        # Set headings & widths
        self.tree.heading("Name", text="Filename", anchor="w")
        self.tree.heading("Size", text="File Size", anchor="w")
        self.tree.heading("Status", text="Status", anchor="w")
        self.tree.heading("Progress", text="Progress", anchor="w")
        self.tree.heading("Speed", text="Transfer Speed", anchor="w")
        self.tree.heading("ETA", text="ETA", anchor="w")
        self.tree.heading("Added At", text="Date Added", anchor="w")
        
        self.tree.column("Name", width=220, minwidth=150)
        self.tree.column("Size", width=90, minwidth=70)
        self.tree.column("Status", width=90, minwidth=70)
        self.tree.column("Progress", width=80, minwidth=60)
        self.tree.column("Speed", width=100, minwidth=80)
        self.tree.column("ETA", width=80, minwidth=60)
        self.tree.column("Added At", width=140, minwidth=100)
        
        self.tree.grid(row=0, column=0, sticky="nsew")
        
        # Add scrollbar to treeview
        sb = ttk.Scrollbar(table_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.grid(row=0, column=1, sticky="ns")
        
        # Bind events
        self.tree.bind("<<TreeviewSelect>>", self.on_table_select)

        # --- ROW 2: Segment/Thread Progress Visualizer Panel ---
        self.thread_panel = ctk.CTkFrame(self)
        self.thread_panel.grid(row=2, column=0, sticky="nsew", padx=10, pady=5)
        
        # Panel Title inside the frame
        self.thread_panel_title = ctk.CTkLabel(self.thread_panel, text="Segmented Thread Progress Monitor", font=ctk.CTkFont(size=12, weight="bold"))
        self.thread_panel_title.pack(anchor="w", padx=15, pady=(8, 2))
        
        # Inner canvas/scrollable frame to host sub-progress bars
        self.thread_scroll_container = ctk.CTkScrollableFrame(self.thread_panel, fg_color="transparent")
        self.thread_scroll_container.pack(fill="both", expand=True, padx=10, pady=(0, 5))
        
        self.lbl_no_selection = ctk.CTkLabel(self.thread_scroll_container, text="Select an active download to view thread segments...", text_color="gray")
        self.lbl_no_selection.pack(pady=20)
        
        # --- ROW 3: Footer Status Strip ---
        self.status_bar = ctk.CTkFrame(self, height=25, corner_radius=0)
        self.status_bar.grid(row=3, column=0, sticky="ew")
        
        self.lbl_status = ctk.CTkLabel(self.status_bar, text="Status: Ready", font=ctk.CTkFont(size=11))
        self.lbl_status.pack(side="left", padx=10)
        
        self.lbl_speed_limit = ctk.CTkLabel(self.status_bar, text="Speed Limit: Unlimited", font=ctk.CTkFont(size=11))
        self.lbl_speed_limit.pack(side="right", padx=10)

        # Initial populate
        self.rebuild_table()

    def open_add_dialog(self):
        dialog = AddDownloadDialog(
            self, 
            self.manager.settings["default_save_dir"], 
            self.manager.settings["default_connections"]
        )
        self.wait_window(dialog)
        if dialog.result:
            url, filename, save_dir, connections = dialog.result
            job = self.manager.add_job(url, filename, save_dir, connections)
            # Auto-start download immediately on add
            self.manager.start_job(job.id)
            self.rebuild_table()
            # Select the newly added row
            self.tree.selection_set(job.id)

    def open_settings_dialog(self):
        dialog = SettingsDialog(self, self.manager)
        self.wait_window(dialog)
        self.update_status_footer()

    def rebuild_table(self):
        # Clear existing items
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        for job_id, job in self.manager.jobs.items():
            self.tree.insert("", "end", iid=job_id, values=(
                job.filename,
                format_size(job.total_size),
                job.status.capitalize(),
                f"{job.get_progress():.1f}%",
                "0 B/s",
                "Unknown",
                job.added_at.split(".")[0].replace("T", " ")
            ))
        self.update_status_footer()

    def get_selected_job_id(self):
        selection = self.tree.selection()
        if selection:
            return selection[0]
        return None

    def resume_selected(self):
        job_id = self.get_selected_job_id()
        if job_id:
            job = self.manager.jobs.get(job_id)
            if job and job.status not in ["downloading", "completed"]:
                self.manager.start_job(job_id)
                self.rebuild_table()

    def pause_selected(self):
        job_id = self.get_selected_job_id()
        if job_id:
            self.manager.pause_job(job_id)
            self.rebuild_table()

    def remove_selected(self):
        job_id = self.get_selected_job_id()
        if not job_id:
            return
            
        job = self.manager.jobs.get(job_id)
        if not job:
            return

        # Prompt confirmation
        ans = messagebox.askyesnocancel(
            "Remove Download", 
            f"Are you sure you want to remove '{job.filename}' from PyDM?\n\nChoose 'Yes' to also delete the downloaded file from disk, or 'No' to keep it."
        )
        if ans is not None:
            delete_disk_file = (ans == True)
            self.manager.delete_job(job_id, delete_files=delete_disk_file)
            self.selected_job_id = None
            self.rebuild_table()
            self.rebuild_thread_bars()

    def on_table_select(self, event):
        job_id = self.get_selected_job_id()
        if job_id != self.selected_job_id:
            self.selected_job_id = job_id
            self.rebuild_thread_bars()

    def rebuild_thread_bars(self):
        # Clear existing bars
        for child in self.thread_scroll_container.winfo_children():
            child.destroy()
        self.active_bar_widgets.clear()
        
        job_id = self.selected_job_id
        if not job_id or job_id not in self.manager.jobs:
            self.lbl_no_selection = ctk.CTkLabel(self.thread_scroll_container, text="Select an active download to view thread segments...", text_color="gray")
            self.lbl_no_selection.pack(pady=20)
            return

        job = self.manager.jobs[job_id]
        
        # If the size is zero or single connections, and not downloading yet
        if not job.chunks:
            lbl = ctk.CTkLabel(self.thread_scroll_container, text=f"Queued / Resolving metadata for {job.filename}...", text_color="lightgreen")
            lbl.pack(pady=20)
            return

        # Add thread labels and progressbars
        self.thread_scroll_container.grid_columnconfigure(1, weight=1)
        
        for idx, chunk in enumerate(job.chunks):
            # Row container
            row_frame = ctk.CTkFrame(self.thread_scroll_container, fg_color="transparent")
            row_frame.pack(fill="x", pady=4, padx=5)
            
            lbl_name = f"Segment #{idx+1}:" if len(job.chunks) > 1 else "Direct Stream:"
            lbl = ctk.CTkLabel(row_frame, text=lbl_name, width=110, anchor="w", font=ctk.CTkFont(size=11, weight="bold"))
            lbl.pack(side="left")
            
            pbar = ctk.CTkProgressBar(row_frame, height=12)
            pbar.pack(side="left", fill="x", expand=True, padx=10)
            pbar.set(0)
            
            lbl_stat = ctk.CTkLabel(row_frame, text="0%", width=60, anchor="e", font=ctk.CTkFont(size=11))
            lbl_stat.pack(side="right")
            
            self.active_bar_widgets.append((pbar, lbl_stat))

    def refresh_loop(self):
        """Ticks periodically to update progress metrics, list values, and thread progress bars."""
        try:
            for job_id, job in self.manager.jobs.items():
                # Check if it exists in tree
                if self.tree.exists(job_id):
                    # Compute details
                    progress_pct = job.get_progress()
                    speed_str = format_speed(job.current_speed) if job.status == "downloading" else "0 B/s"
                    eta_str = format_eta(job.eta) if job.status == "downloading" else ("Finished" if job.status == "completed" else "Unknown")
                    
                    if job.status == "failed":
                        status_display = f"Failed ({job.error_message[:20]})"
                    else:
                        status_display = job.status.capitalize()

                    self.tree.item(job_id, values=(
                        job.filename,
                        format_size(job.total_size),
                        status_display,
                        f"{progress_pct:.1f}%",
                        speed_str,
                        eta_str,
                        job.added_at.split(".")[0].replace("T", " ")
                    ))

            # Update selected job's thread visualizer bars
            if self.selected_job_id and self.selected_job_id in self.manager.jobs:
                job = self.manager.jobs[self.selected_job_id]
                
                # Check if we transitioned from no chunks to chunks
                if job.chunks and len(self.active_bar_widgets) != len(job.chunks):
                    self.rebuild_thread_bars()
                
                if job.chunks and len(self.active_bar_widgets) == len(job.chunks):
                    for idx, chunk in enumerate(job.chunks):
                        start = chunk["start"]
                        end = chunk["end"]
                        downloaded = chunk.get("downloaded", 0)
                        
                        if end == "" or end == 0:
                            # Indeterminate or unknown size stream
                            pct = 1.0 if job.status == "completed" else 0.5
                            text = "Streaming..."
                        else:
                            size = end - start + 1
                            pct = min(1.0, downloaded / size) if size > 0 else 0.0
                            text = f"{pct*100:.1f}%"
                        
                        pbar, lbl_stat = self.active_bar_widgets[idx]
                        pbar.set(pct)
                        lbl_stat.configure(text=text)

            self.update_status_footer()
        except Exception as e:
            # Prevent background loop crash from printing errors
            pass
            
        self.after(500, self.refresh_loop)

    def update_status_footer(self):
        # Update speed limit status text
        limit = self.manager.settings["speed_limit_kb"]
        limit_text = f"Speed Limit: {limit} KB/s" if limit > 0 else "Speed Limit: Unlimited"
        self.lbl_speed_limit.configure(text=limit_text)

        # Count active downloads
        active_cnt = sum(1 for j in self.manager.jobs.values() if j.status == "downloading")
        if active_cnt > 0:
            total_speed = sum(j.current_speed for j in self.manager.jobs.values() if j.status == "downloading")
            self.lbl_status.configure(text=f"Status: Downloading {active_cnt} files @ {format_speed(total_speed)}")
        else:
            self.lbl_status.configure(text="Status: Ready")

    def on_close(self):
        # Stop background loops and threads
        self.manager.stop_monitor()
        self.destroy()


def run_gui():
    app = PyDMGUI()
    app.mainloop()

if __name__ == "__main__":
    run_gui()
