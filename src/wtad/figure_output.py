"""Save figures with fixed file metadata and SVG IDs."""


def save_figure(figure, path, *, dpi=None):
    import matplotlib

    metadata = {
        ".png": {"Software": None},
        ".pdf": {"CreationDate": None, "ModDate": None},
        ".svg": {"Date": None},
    }
    with matplotlib.rc_context({"svg.hashsalt": "wtad"}):
        figure.savefig(path, dpi=dpi, metadata=metadata[path.suffix])
