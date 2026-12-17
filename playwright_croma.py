HEADLESS = os.environ.get("CROMA_HEADLESS", "0") == "1"
CHANNEL = os.environ.get("CROMA_CHANNEL") or None


def _start_virtual_display_if_needed(headless):
    """Start a temporary Xvfb display for headed Chromium when DISPLAY is absent.

    Returns the Xvfb process started by this function, or None when no process
    was needed. The caller must stop a returned process after closing Chromium.
    """
    if headless or os.environ.get("DISPLAY"):
        return None

    xvfb_path = shutil.which("Xvfb")
    if not xvfb_path:
        raise RuntimeError(
            "CROMA_HEADLESS=0 requests a headed browser, but no DISPLAY is set "
            "and Xvfb is not installed. Deploy with an environment that includes "
            "Xvfb (for example, the official Playwright Docker image), or set "
            "CROMA_HEADLESS=1."
        )

    # Pick an unused display number so parallel services are less likely to clash.
    display_number = None
    for number in range(90, 120):
        socket_path = Path(f"/tmp/.X11-unix/X{number}")
        lock_path = Path(f"/tmp/.X{number}-lock")
        if not socket_path.exists() and not lock_path.exists():
            display_number = number
            break

    if display_number is None:
        raise RuntimeError("Could not find a free Xvfb display number (90-119).")

    display = f":{display_number}"
    process = subprocess.Popen(
        [
            xvfb_path,
            display,
            "-screen",
            "0",
            "1366x900x24",
            "-nolisten",
            "tcp",
            "-ac",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )

    socket_path = Path(f"/tmp/.X11-unix/X{display_number}")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if process.poll() is not None:
            error_output = process.stderr.read() if process.stderr else ""
            raise RuntimeError(
                f"Xvfb exited before its display became ready. {error_output.strip()}"
            )
        if socket_path.exists():
            os.environ["DISPLAY"] = display
            print(f"Started virtual display: DISPLAY={display}")
            return process
        time.sleep(0.1)

    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    error_output = process.stderr.read() if process.stderr else ""
    raise RuntimeError(
        f"Xvfb did not become ready on {display}. {error_output.strip()}"
    )


def _stop_virtual_display(process):
    """Stop only the Xvfb process started by this scraper."""
    if process is None:
        return

    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def get_text(card, selector):
    element = card.locator(selector).first
    if element.count() == 0:
        return ""
    return element.inner_text().strip()


def wait_for_more_products(page, previous_count, timeout_ms=15000):
    """Wait until clicking 'View More' has added new product cards."""
    try:
        page.wait_for_function(
            "(count) => document.querySelectorAll('li.product-item').length > count",
            arg=previous_count,
            timeout=timeout_ms,
        )
        return True
    except Exception:
        return False


def _raise_if_access_denied(page, response):
    """Report an explicit access denial instead of misreporting missing selectors."""
    status = response.status if response is not None else None
    try:
        body_text = page.locator("body").inner_text(timeout=5000)
    except Exception:
        body_text = ""

    lowered = body_text.lower()
    denied_text = (
        "access denied" in lowered
        or "errors.edgesuite.net" in lowered
    )
    if status in (403, 429) or denied_text:
        raise RuntimeError(
            "Croma denied this request"
            + (f" (HTTP {status})" if status is not None else "")
            + ". The page appears to be blocked by the site's access controls. "
            "This scraper does not attempt to bypass that restriction."
        )


def scrape_croma(pages=3, output="croma_raw.csv"):
    """Scrape the currently accessible Croma listing and save it as a CSV."""
    if not isinstance(pages, int) or pages < 1:
        raise ValueError("pages must be a positive integer")

    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    debug_path = output_path.with_name("croma_debug.png")
    records = []
    virtual_display = None
    browser = None

    try:
        if not HEADLESS and not os.environ.get("DISPLAY"):
            virtual_display = _start_virtual_display_if_needed(HEADLESS)

        with sync_playwright() as p:
            launch_options = {"headless": HEADLESS}
            if CHANNEL:
                launch_options["channel"] = CHANNEL

            print(f"Croma browser mode: {'headless' if HEADLESS else 'headed'}")
            print(f"DISPLAY: {os.environ.get('DISPLAY', '(not set)')}")

            browser = p.chromium.launch(**launch_options)
            context = browser.new_context(
                locale="en-IN",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()

            response = page.goto(
                URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )
            _raise_if_access_denied(page, response)

            try:
                page.locator(CARD).first.wait_for(timeout=30000)
            except Exception as error:
                # Capture the returned page to help distinguish a selector change
                # from a website access denial.
                page.screenshot(path=str(debug_path), full_page=True)
                _raise_if_access_denied(page, response)
                raise RuntimeError(
                    "No Croma product cards appeared. A screenshot was saved to "
                    f"{debug_path}. Check whether the page layout changed."
                ) from error

            for round_number in range(1, pages + 1):
                page.mouse.wheel(0, 20000)
                page.wait_for_timeout(2000)

                if round_number == pages:
                    break

                button = page.locator(VIEW_MORE)
                if button.count() == 0:
