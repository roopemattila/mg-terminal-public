

def test_fuzzy_match_respects_numbers():
    """IREN Exhibit 21: "IE US Hardware 3 LLC" was merged into "IE US Hardware 1 Inc."."""
    from mgterminal.resolve.names import CompanyResolver

    r = CompanyResolver()
    one = r.resolve("IE US Hardware 1 Inc.")
    three = r.resolve("IE US Hardware 3 LLC")
    assert one.id != three.id
    assert r.resolve("IE US Hardware 1 Inc").id == one.id


def test_supermicro_brand_maps_to_sec_name():
    from mgterminal.resolve.names import canonical_key

    assert canonical_key("Supermicro") == canonical_key("Super Micro Computer, Inc.")
