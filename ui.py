import os
import shutil
import tempfile

try:
    from qt.core import QMenu
except ImportError:
    from PyQt5.Qt import QMenu

from calibre.gui2 import Dispatcher, error_dialog, info_dialog, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.threaded_jobs import ThreadedJob

from calibre_plugins.comic_compressor.config import prefs

COMIC_FORMATS = ('CBZ', 'CBR', 'CB7')


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if abs(n) < 1024 or unit == 'GB':
            return '%.1f %s' % (n, unit) if unit != 'B' else '%d B' % n
        n /= 1024.0


def compress_books(tasks, opts_dict, tdir, abort=None, log=None, notifications=None):
    """Runs in calibre's job thread. tasks: list of (book_id, title, fmt, path)."""
    from calibre_plugins.comic_compressor.compressor import Options, compress_archive
    opts = Options(**opts_dict)
    results = []
    total = len(tasks)
    for i, (book_id, title, fmt, path) in enumerate(tasks):
        if abort.is_set():
            break
        notifications.put((i / total, 'Compressing: %s' % title))
        dest = os.path.join(tdir, '%d.cbz' % book_id)

        def progress(done, pages, i=i, title=title):
            notifications.put(((i + done / max(pages, 1)) / total,
                               '%s  (page %d/%d)' % (title, done, pages)))
        try:
            st = compress_archive(path, dest, opts, abort=abort, progress=progress, log=log)
        except KeyboardInterrupt:
            break
        except Exception as e:
            import traceback
            log.error('FAILED: %s [%s]: %s' % (title, fmt, e))
            log.debug(traceback.format_exc())
            results.append({'book_id': book_id, 'title': title, 'fmt': fmt, 'error': str(e)})
            continue
        log.info('%s [%s]: %s -> %s (%d of %d pages recompressed, %d converted from WebP/BMP/TIFF)' % (
            title, fmt, human(st['old_size']), human(st['new_size']), st['changed'], st['pages'], st['converted']))
        st.update(book_id=book_id, title=title, fmt=fmt, dest=dest, src=path)
        results.append(st)
    return results


class ComicCompressorAction(InterfaceAction):

    name = 'Comic Compressor'
    action_spec = ('Compress comics', None, 'Shrink the selected CBZ/CBR/CB7 comics', None)
    action_type = 'current'
    dont_add_to = frozenset(['context-menu-device'])

    def genesis(self):
        icon = get_icons('images/icon.png', 'Comic Compressor')  # noqa: F821 – injected by calibre
        self.qaction.setIcon(icon)
        self.qaction.triggered.connect(self.compress_selected)
        m = QMenu(self.gui)
        m.addAction(icon, 'Compress selected comics', self.compress_selected)
        m.addAction('Delete a duplicate format (e.g. EPUB when a CBZ exists)...', self.remove_duplicate_format)
        m.addSeparator()
        m.addAction('Settings...', self.show_settings)
        self.qaction.setMenu(m)

    def show_settings(self):
        self.interface_action_base_plugin.do_user_config(self.gui)

    # ------------------------------------------------------------------
    def remove_duplicate_format(self):
        from calibre_plugins.comic_compressor.remove_formats import RemoveFormatDialog
        db = self.gui.current_db.new_api
        rows = self.gui.library_view.selectionModel().selectedRows()
        ids = [self.gui.library_view.model().id(r) for r in rows]
        d = RemoveFormatDialog(self.gui, db, ids)
        if not d.exec():
            return
        ids, fmt = d.found, d.remove_box.currentText().upper()
        if not ids:
            return
        if not question_dialog(self.gui, 'Delete %s files?' % fmt,
                               '<p>Delete the <b>%s</b> file from <b>%d</b> book(s)?</p>'
                               '<p>The other formats of these books are kept. Deleted files go to '
                               "calibre's trash.</p>" % (fmt, len(ids))):
            return
        db.remove_formats({i: (fmt,) for i in ids})
        view = self.gui.library_view
        view.model().refresh_ids(ids, current_row=view.currentIndex().row())
        if hasattr(self.gui, 'tags_view'):
            self.gui.tags_view.recount()
        info_dialog(self.gui, 'Done', '%s deleted from %d book(s).' % (fmt, len(ids)), show=True)

    # ------------------------------------------------------------------
    def compress_selected(self):
        rows = self.gui.library_view.selectionModel().selectedRows()
        if not rows:
            return error_dialog(self.gui, 'No books selected',
                                'Select one or more comics in the library first.', show=True)
        db = self.gui.current_db.new_api
        ids = [self.gui.library_view.model().id(r) for r in rows]

        tasks = []
        for book_id in ids:
            fmts = {f.upper() for f in (db.formats(book_id) or ())}
            # Prefer an existing CBZ so we never overwrite it with a converted CBR
            for fmt in COMIC_FORMATS:
                if fmt in fmts:
                    path = db.format_abspath(book_id, fmt)
                    if path and os.path.exists(path):
                        tasks.append((book_id, db.field_for('title', book_id), fmt, path))
                    break
        if not tasks:
            return error_dialog(self.gui, 'No comics found',
                                'None of the selected books has a CBZ, CBR or CB7 file.', show=True)

        size = sum(os.path.getsize(t[3]) for t in tasks)
        if len(tasks) > 1 and not question_dialog(
                self.gui, 'Compress comics?',
                '<p>Compress <b>%d</b> comics (%s in total)?</p>'
                '<p>The files in your library will be replaced with the smaller versions. '
                'This runs in the background, you can keep using calibre.</p>' % (len(tasks), human(size))):
            return

        opts = dict(output_format=prefs['output_format'], quality=prefs['quality'],
                    max_width=prefs['max_width'], max_height=prefs['max_height'],
                    auto_grayscale=prefs['auto_grayscale'], threads=prefs['threads'])
        tdir = tempfile.mkdtemp(prefix='calibre_comic_compressor_')
        job = ThreadedJob('comic_compressor', 'Compress %d comic(s)' % len(tasks),
                          compress_books, (tasks, opts, tdir), {},
                          self._make_callback(tdir), max_concurrent_count=1)
        self.gui.job_manager.run_threaded_job(job)
        self.gui.status_bar.show_message('Compressing %d comic(s) in the background...' % len(tasks), 3000)

    def _make_callback(self, tdir):
        # ThreadedJob calls its callback from the worker thread. Dialogs and
        # library refreshes must happen on the GUI thread, so route the call
        # through a Dispatcher (a queued Qt signal). Keep a reference so it is
        # not garbage collected before the job finishes.
        if not hasattr(self, '_dispatchers'):
            self._dispatchers = []
        holder = []

        def done(job):
            try:
                self.job_done(job, tdir)
            finally:
                if holder and holder[0] in self._dispatchers:
                    self._dispatchers.remove(holder[0])
        d = Dispatcher(done)
        holder.append(d)
        self._dispatchers.append(d)
        return d

    # ------------------------------------------------------------------
    def job_done(self, job, tdir):
        try:
            if job.failed:
                return self.gui.job_exception(job, dialog_title='Comic compression failed')
            self.apply_results(job.result or [], job)
        finally:
            shutil.rmtree(tdir, ignore_errors=True)

    def apply_results(self, results, job):
        db = self.gui.current_db.new_api
        min_saving = prefs['min_saving_percent'] / 100.0
        replaced, skipped, failed, fixed = [], [], [], []
        saved = 0
        for r in results:
            if 'error' in r:
                failed.append(r['title'])
                continue
            old, new = r['old_size'], r['new_size']
            # Files where pages had to be converted for e-reader compatibility
            # (e.g. WebP -> JPEG) are always replaced, even if they grow.
            if not r.get('converted') and new > old * (1 - min_saving):
                skipped.append(r['title'])
                continue
            if r.get('converted'):
                fixed.append(r['title'])
            book_id, fmt = r['book_id'], r['fmt']
            # Make sure the book still has the file we compressed
            if not db.has_format(book_id, fmt):
                skipped.append(r['title'])
                continue
            if prefs['keep_backup']:
                db.add_format(book_id, 'ORIGINAL_' + fmt, r['src'], run_hooks=False)
            if not db.add_format(book_id, 'CBZ', r['dest'], run_hooks=False, replace=True):
                failed.append(r['title'])
                continue
            if fmt != 'CBZ' and prefs['remove_original_format']:
                db.remove_formats({book_id: (fmt,)})
            replaced.append(book_id)
            saved += old - new

        if replaced:
            view = self.gui.library_view
            view.model().refresh_ids(replaced, current_row=view.currentIndex().row())
            if hasattr(self.gui, 'tags_view'):
                self.gui.tags_view.recount()

        msg = ['<p><b>%d</b> comic(s) updated, <b>%s</b> %s.</p>' % (
            len(replaced), human(abs(saved)), 'saved' if saved >= 0 else 'added')]
        if fixed:
            msg.append('<p>%d made e-reader compatible (WebP/BMP/TIFF pages converted to JPEG, '
                       'which can make the file a little bigger).</p>' % len(fixed))
        if skipped:
            msg.append('<p>%d left unchanged (already small enough).</p>' % len(skipped))
        if failed:
            msg.append('<p style="color:red">%d failed: %s</p>' % (len(failed), ', '.join(failed[:10])))
        info_dialog(self.gui, 'Comic compression finished', ''.join(msg),
                    det_msg=job.details if hasattr(job, 'details') else '', show=True)
