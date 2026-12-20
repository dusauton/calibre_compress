from calibre.customize import InterfaceActionBase


class ComicCompressorPlugin(InterfaceActionBase):
    name = 'Comic Compressor'
    description = ('Shrink CBZ, CBR and CB7 comics and manga by recompressing, '
                   'resizing and (optionally) converting their page images. '
                   'The result is always saved as CBZ. Can also delete duplicate '
                   'formats, e.g. the EPUB of a manga that also exists as CBZ.')
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'Generated with Claude'
    version = (1, 1, 0)
    minimum_calibre_version = (5, 0, 0)

    actual_plugin = 'calibre_plugins.comic_compressor.ui:ComicCompressorAction'

    def is_customizable(self):
        return True

    def config_widget(self):
        from calibre_plugins.comic_compressor.config import ConfigWidget
        return ConfigWidget()

    def save_settings(self, config_widget):
        config_widget.save_settings()
