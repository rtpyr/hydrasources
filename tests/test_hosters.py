import pytest

from hydra_sources.hosters import SOURCE_ONLY_PREFIXES, hoster_for


@pytest.mark.parametrize(
    "uri,name",
    [
        ("https://vikingfile.com/f/JpTRmUmMlv", "VikingFile"),
        ("https://datanodes.to/bgbig5l4xgwb/HARMA.rar", "Datanodes"),
        ("https://gofile.io/d/abc", "Gofile"),
        ("https://pixeldrain.com/u/abc", "PixelDrain"),
        ("https://www.mediafire.com/file/x/y", "Mediafire"),
        ("https://fuckingfast.co/abc", "FuckingFast"),
        ("https://www.rootz.so/d/abc", "Rootz"),
        ("https://1fichier.com/?abc", "1fichier"),
        ("https://archive.org/download/item-1/file.zip", "Archive.org"),
        ("magnet:?xt=urn:btih:abc", "Torrent"),
        ("https://filekeeper.net/75zvuozsfrxq/Game.rar", "FileKeeper"),  # experimental
    ],
)
def test_supported(uri, name):
    assert hoster_for(uri).name == name


@pytest.mark.parametrize(
    "uri",
    [
        "https://filesyard.com/f/bSYjenmtVB",          # ZeiLink hoster, not in Hydra
        "https://itsfileditchfiles.st/a/b/c.rar",
        "https://datavaults.co/x/y",
        "http://vikingfile.com/f/x",                    # not https
        "https://vikingfile.com",                       # no path
        "https://vikingfile.com/f/a b",                 # space
        "https://mediafire.com/file/x",                 # docs require www.
        "https://archive.org/download/item-1/",         # not a file
        "https://example.com/game.torrent",
        "https://datanodes.to.evil.example/x",          # lookalike host
        "https://vikingfile.com@evil.example/x",
        "magnet:xt",
        "",
        None,
        *[p + "abc" for p in SOURCE_ONLY_PREFIXES],      # source-only / feature-flagged
    ],
)
def test_unsupported(uri):
    assert hoster_for(uri) is None
