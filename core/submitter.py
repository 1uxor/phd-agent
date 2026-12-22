"""Playwright-based form submitter for doctorat.gouv.fr (dry-run by default).

The site has two candidature paths:
1. External URL (e.g. ADUM): package is saved locally, marked needs_manual.
2. Direct "Formulaire de mise en relation" on the SPA: Playwright fills the form.

Selectors for path 2 must be discovered with `playwright codegen` and updated below.
Run: python -m uv run playwright codegen https://app.doctorat.gouv.fr
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import yaml
from sqlmodel import Session, select

from core.db import init_db
from core.models import AgentLog, Offer

PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.yaml"
GENERATED_DIR = Path(__file__).resolve().parent.parent / "data" / "cv" / "generated"
APPLICATIONS_DIR = Path(__file__).resolve().parent.parent / "data" / "applications"

# SPA base URL and offer page pattern.
# The SPA uses path-based routing. Update this if the pattern changes.
SPA_BASE_URL = "https://app.doctorat.gouv.fr"

# Selectors for the per-offer contact form (DSFR design system).
# These MUST be verified with `playwright codegen` and updated as needed.
# Current selectors are provisional — run codegen to discover the real ones.
SELECTORS = {
    # Per-offer "mise en relation" button (within the offer detail page)
    "mise_en_relation": (
        'button:has-text("Mise en relation"), '
        'a:has-text("Mise en relation"), '
        'button:has-text("Candidater"), '
        'a:has-text("Candidater")'
    ),
    # Form fields (labels from DSFR forms use <label> with for= attribute)
    "nom_complet": 'input[id*="nom"], input[name*="nom"]',
    "email": 'input[type="email"], input[id*="mail"], input[name*="mail"]',
    "message": "textarea",
    "file_input": 'input[type="file"]',
    "submit": (
        'button[type="submit"]:has-text("Envoyer"), '
        'button:has-text("Envoyer")'
    ),
    # Blockers — stop and return needs_manual
    "captcha": (
        '[class*="captcha"], [id*="captcha"], '
        'iframe[src*="captcha"], iframe[src*="recaptcha"]'
    ),
    "login": 'form[action*="login"], [class*="login"], input[name="password"]',
}

# External platforms that require manual submission (authentication, complex forms)
EXTERNAL_PLATFORMS = ["adum.fr", "theses.fr"]


@dataclass
class SubmitResult:
    """Result of a submission attempt."""

    status: str  # submitted, dry_run_success, needs_manual, submit_failed
    screenshot_before: str = ""
    screenshot_after: str = ""
    message: str = ""
    errors: list[str] = field(default_factory=list)


def _load_profile() -> dict:
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))


def _get_results(offer_id: int) -> dict | None:
    path = GENERATED_DIR / str(offer_id) / "results.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _check_approval(offer_id: int) -> dict | None:
    path = GENERATED_DIR / str(offer_id) / "approval.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _count_today_submissions() -> int:
    """Count offers submitted today via agent_logs."""
    engine = init_db()
    today = date.today()
    with Session(engine) as session:
        logs = session.exec(
            select(AgentLog).where(
                AgentLog.node == "submitter",
                AgentLog.status == "success",
            )
        ).all()
        count = sum(
            1
            for log in logs
            if log.created_at and log.created_at.date() == today
        )
    return count


def _is_external_platform(url: str | None) -> bool:
    """Check if the candidature URL points to an external platform like ADUM."""
    if not url:
        return False
    return any(platform in url.lower() for platform in EXTERNAL_PLATFORMS)


def _save_package_for_manual(offer: Offer, offer_id: int) -> Path:
    """Copy generated files to data/applications/{offer_id}/ for manual submission."""
    src_dir = GENERATED_DIR / str(offer_id)
    dst_dir = APPLICATIONS_DIR / str(offer_id)
    dst_dir.mkdir(parents=True, exist_ok=True)

    for filename in ["cv.pdf", "aptitude.pdf", "results.json"]:
        src = src_dir / filename
        if src.exists():
            shutil.copy2(src, dst_dir / filename)

    # Copy motivation message as plain text for easy pasting
    results = _get_results(offer_id)
    if results:
        message = results.get("motivation_message", "")
        approval = _check_approval(offer_id)
        if approval and approval.get("edited_message"):
            message = approval["edited_message"]
        (dst_dir / "message.txt").write_text(message, encoding="utf-8")

    # Write instructions
    instructions = {
        "offer_id": offer_id,
        "title": offer.these_titre_anglais or offer.these_titre,
        "supervisor": f"{offer.direction_these_prenom or ''} {offer.direction_these_nom or ''}".strip(),
        "url_candidature": offer.url_candidature,
        "url_infos": offer.url_infos_complementaires,
        "instructions": (
            "Submit manually:\n"
            "1. Open the candidature URL above\n"
            "2. Upload cv.pdf and aptitude.pdf\n"
            "3. Paste the motivation message from message.txt\n"
            "4. Fill in your personal details from profile.yaml"
        ),
        "created_at": datetime.now(UTC).isoformat(),
    }
    (dst_dir / "instructions.json").write_text(
        json.dumps(instructions, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return dst_dir


def submit_offer(offer: Offer, dry_run: bool | None = None) -> SubmitResult:
    """Submit an approved offer to doctorat.gouv.fr.

    Args:
        offer: The Offer to submit.
        dry_run: Override dry-run setting. If None, reads SUBMIT_DRY_RUN env var.

    Returns:
        SubmitResult with status and screenshot paths.
    """
    offer_id = offer.id
    if dry_run is None:
        dry_run = os.getenv("SUBMIT_DRY_RUN", "true").lower() in ("true", "1", "yes")

    profile = _load_profile()
    results = _get_results(offer_id)

    # --- Gate checks ---
    if not results:
        return SubmitResult(
            status="submit_failed",
            message=f"No results.json for offer {offer_id}. Run 'cli apply' first.",
        )

    if not results.get("critic_pass"):
        return SubmitResult(
            status="submit_failed",
            message=f"Offer {offer_id} did not pass critic checks.",
        )

    # Daily cap
    max_per_day = profile.get("max_submissions_per_day", 5)
    today_count = _count_today_submissions()
    if today_count >= max_per_day:
        return SubmitResult(
            status="submit_failed",
            message=f"Daily submission cap reached ({today_count}/{max_per_day}).",
        )

    # --- Case: External platform (ADUM, etc.) ---
    if _is_external_platform(offer.url_candidature):
        pkg_dir = _save_package_for_manual(offer, offer_id)
        return SubmitResult(
            status="needs_manual",
            message=(
                f"Candidature goes through external platform. "
                f"Package saved to {pkg_dir}/\n"
                f"  URL: {offer.url_candidature}\n"
                f"  Files: cv.pdf, aptitude.pdf, message.txt"
            ),
        )

    # --- Case: No online candidature ---
    online = (offer.candidature_en_ligne_possible or "").lower() == "oui"
    if not online:
        pkg_dir = _save_package_for_manual(offer, offer_id)
        return SubmitResult(
            status="needs_manual",
            message=(
                f"Online submission not available. "
                f"Package saved to {pkg_dir}. "
                f"External URL: {offer.url_candidature or 'N/A'}"
            ),
        )

    # --- Case: Direct form on doctorat.gouv.fr ---
    return _submit_via_playwright(offer, results, profile, dry_run)


def _submit_via_playwright(
    offer: Offer,
    results: dict,
    profile: dict,
    dry_run: bool,
) -> SubmitResult:
    """Fill the doctorat.gouv.fr contact form using Playwright."""
    from playwright.sync_api import TimeoutError as PwTimeout
    from playwright.sync_api import sync_playwright

    offer_id = offer.id
    out_dir = GENERATED_DIR / str(offer_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    screenshot_before = str(out_dir / "submit_before.png")
    screenshot_after = str(out_dir / "submit_after.png")

    cv_pdf = out_dir / "cv.pdf"
    aptitude_pdf = out_dir / "aptitude.pdf"

    if not cv_pdf.exists() or not aptitude_pdf.exists():
        return SubmitResult(
            status="submit_failed",
            message="PDF files not found. Run 'cli apply' first.",
        )

    # Get the final message (may have been edited during approval)
    message = results.get("motivation_message", "")
    approval = _check_approval(offer.id)
    if approval and approval.get("edited_message"):
        message = approval["edited_message"]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
            )
            page = context.new_page()

            # Navigate to the SPA, then to the specific offer
            print(f"  Navigating to offer {offer_id} on doctorat.gouv.fr...")
            page.goto(SPA_BASE_URL, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)

            # Navigate to the offer detail page
            offer_url = f"{SPA_BASE_URL}/offre/{offer_id}"
            page.goto(offer_url, wait_until="commit", timeout=15000)
            page.wait_for_timeout(5000)

            # Check for blockers
            if page.locator(SELECTORS["captcha"]).count() > 0:
                page.screenshot(path=screenshot_before, full_page=True)
                browser.close()
                return SubmitResult(
                    status="needs_manual",
                    screenshot_before=screenshot_before,
                    message="CAPTCHA detected. Submit manually.",
                )

            if page.locator(SELECTORS["login"]).count() > 0:
                page.screenshot(path=screenshot_before, full_page=True)
                browser.close()
                return SubmitResult(
                    status="needs_manual",
                    screenshot_before=screenshot_before,
                    message="Login required. Submit manually.",
                )

            # Look for the per-offer "mise en relation" button
            mer_btn = page.locator(SELECTORS["mise_en_relation"])
            if mer_btn.count() > 0:
                print("  Found 'Mise en relation' button, clicking...")
                mer_btn.first.click()
                page.wait_for_timeout(3000)
            else:
                print("  No 'Mise en relation' button found on offer page.")
                # Take a screenshot of whatever page we're on for debugging
                page.screenshot(path=screenshot_before, full_page=True)
                browser.close()
                # Fall back to manual with saved package
                _save_package_for_manual(
                    offer, offer_id,
                )
                return SubmitResult(
                    status="needs_manual",
                    screenshot_before=screenshot_before,
                    message=(
                        "Could not find the contact form on the offer page. "
                        "Package saved for manual submission. "
                        "Run 'playwright codegen' to discover the correct selectors."
                    ),
                )

            # Fill form fields
            _fill_field(page, SELECTORS["nom_complet"], profile.get("name", ""))
            _fill_field(page, SELECTORS["email"], profile.get("email", ""))

            # Message
            msg_el = page.locator(SELECTORS["message"])
            if msg_el.count() > 0:
                msg_el.first.fill(message)

            # File uploads
            file_inputs = page.locator(SELECTORS["file_input"])
            if file_inputs.count() >= 2:
                file_inputs.nth(0).set_input_files(str(cv_pdf))
                file_inputs.nth(1).set_input_files(str(aptitude_pdf))
            elif file_inputs.count() == 1:
                file_inputs.first.set_input_files([str(cv_pdf), str(aptitude_pdf)])

            # Screenshot before send
            page.wait_for_timeout(1000)
            page.screenshot(path=screenshot_before, full_page=True)
            print(f"  Screenshot saved: {screenshot_before}")

            if dry_run:
                print("  DRY RUN: form filled, stopping before send.")
                browser.close()
                return SubmitResult(
                    status="dry_run_success",
                    screenshot_before=screenshot_before,
                    message="Dry run completed. Form filled but not submitted.",
                )

            # Click send
            submit_btn = page.locator(SELECTORS["submit"])
            if submit_btn.count() == 0:
                browser.close()
                return SubmitResult(
                    status="submit_failed",
                    screenshot_before=screenshot_before,
                    message="Submit button not found on form.",
                )

            print("  Clicking submit...")
            submit_btn.first.click()
            page.wait_for_timeout(3000)

            # Confirmation screenshot
            page.screenshot(path=screenshot_after, full_page=True)
            print(f"  Confirmation screenshot: {screenshot_after}")

            browser.close()

            return SubmitResult(
                status="submitted",
                screenshot_before=screenshot_before,
                screenshot_after=screenshot_after,
                message="Application submitted successfully.",
            )

    except PwTimeout as e:
        return SubmitResult(
            status="submit_failed",
            message=f"Timeout: {e}",
        )
    except Exception as e:
        return SubmitResult(
            status="submit_failed",
            message=f"Error: {e}",
        )


def _fill_field(page, selector: str, value: str) -> None:
    """Safely fill a form field if it exists."""
    el = page.locator(selector)
    if el.count() > 0 and value:
        try:
            el.first.fill(value)
        except Exception:
            pass
