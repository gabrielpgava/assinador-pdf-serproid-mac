from serproid_pdf_signer.signer import SignatureBox


def test_top_left_round_trip():
    page_h = 842.0
    box = SignatureBox(page=2, x0=132.0, y0=438.0, x1=463.0, y1=504.0)
    x, y_top, w, h = box.to_top_left(page_h)

    assert x == 132.0
    assert w == 331.0
    assert h == 66.0
    assert y_top == page_h - 504.0

    reconstructed = SignatureBox.from_top_left(
        page=2, page_height=page_h, x=x, y=y_top, w=w, h=h
    )
    assert reconstructed == box


def test_clamped_enforces_minimum_and_page_bounds():
    tiny = SignatureBox(page=0, x0=550.0, y0=820.0, x1=580.0, y1=835.0)
    clamped = tiny.clamped(page_width=595.0, page_height=842.0)

    assert clamped.width == 120.0
    assert clamped.height == 40.0
    assert clamped.x1 <= 595.0
    assert clamped.y1 <= 842.0
    assert clamped.x0 >= 0.0
    assert clamped.y0 >= 0.0
