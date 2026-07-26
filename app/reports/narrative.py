"""Long-form narrative risk reports.

Turns a completed analysis into a written report an underwriter, credit officer,
or facilities director can read end to end - prose, not a metrics dump. The
offline composer produces around 900 words; the LLM path is prompted for
1,800-3,000 and accepted above 600.

Two generators, tried in order:

1. **Gemini** (free tier works): when GEMINI_API_KEY is set, the numeric facts
   of the analysis are sent to the Gemini API with strict instructions to write
   only from the supplied evidence. No SDK — a single HTTPS call via urllib,
   in keeping with the rest of the codebase.
2. **Local composer**: with no key (or on any API failure) a deterministic
   writer assembles the same report from templated, data-driven prose. Fully
   offline, same structure, same facts.

Every number in the prompt comes from the analysis itself, so the model's job
is wording, not judgment — the risk calls stay with the pipeline.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.config.settings import get_settings

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

REPORT_SECTIONS = [
    "Executive summary",
    "The asset and the question asked",
    "How the evidence was gathered",
    "What the satellite record shows",
    "Terrain and drainage",
    "The event window in detail",
    "Financial interpretation",
    "Data quality and limitations",
    "Recommendation",
]


def build_narrative_report(analysis: dict[str, Any]) -> dict[str, Any]:
    """Write the narrative report using the best configured provider.

    Provider ladder, best first: Anthropic Claude and OpenAI (paid keys,
    excellent wording), Perplexity (paid), Gemini (a free key is enough for a
    decent report — the "mock" tier), and finally the offline composer, which
    can never fail. NARRATIVE_PROVIDER pins a specific rung of the ladder.
    """
    brief = analysis_brief(analysis)
    prompt = _narrative_prompt(brief)
    settings = get_settings()

    ladder: list[tuple[str, Any, str | None, str]] = [
        ("anthropic", _generate_with_anthropic, settings.anthropic_api_key, settings.anthropic_model),
        ("openai", _generate_with_openai, settings.openai_api_key, settings.openai_model),
        ("perplexity", _generate_with_perplexity, settings.perplexity_api_key, settings.perplexity_model),
        ("gemini", _generate_with_gemini, settings.gemini_api_key, settings.gemini_model),
    ]
    if settings.narrative_provider:
        ladder = [rung for rung in ladder if rung[0] == settings.narrative_provider.lower()]

    for provider, generate, api_key, model in ladder:
        if not api_key:
            continue
        try:
            text = generate(prompt, api_key, model)
            if text and len(text.split()) >= 600:
                return _package(text, f"{provider}:{model}", _tier_for(provider))
        except (urllib.error.URLError, urllib.error.HTTPError, KeyError, ValueError, TimeoutError):
            continue  # try the next rung — the report must never fail
    return _package(_compose_local_narrative(brief), "local-composer", "offline")


def _tier_for(provider: str) -> str:
    return {"anthropic": "premium", "openai": "premium", "perplexity": "premium", "gemini": "free"}[provider]


def _package(text: str, generator: str, quality_tier: str) -> dict[str, Any]:
    return {
        "report_markdown": text,
        "word_count": len(text.split()),
        "generator": generator,
        "quality_tier": quality_tier,
    }


def analysis_brief(analysis: dict[str, Any]) -> dict[str, Any]:
    """The facts of an analysis, minus images and geometry, for prompt or template."""
    asset = analysis.get("asset", {})
    risk = analysis.get("risk", {})
    frequency = analysis.get("flood_frequency", {}) or {}
    terrain = analysis.get("terrain", {}) or {}
    financial = analysis.get("financial", {}) or {}
    metrics = analysis.get("metrics", {}) or {}
    scenes = analysis.get("scenes", {}) or {}
    imagery = analysis.get("imagery", {}) or {}
    return {
        "imagery_legend": imagery.get("legend"),
        "imagery_scenes": {
            "before_scene_id": imagery.get("before_scene_id"),
            "after_scene_id": imagery.get("after_scene_id"),
        },
        "asset_id": asset.get("asset_id"),
        "asset_name": asset.get("asset_name"),
        "asset_category": financial.get("asset_category") or analysis.get("asset_category"),
        "asset_value": financial.get("asset_value"),
        "risk_score": risk.get("score"),
        "risk_level": risk.get("level"),
        "risk_reasons": risk.get("main_reasons", []),
        "findings": [
            {"title": f.get("title"), "detail": f.get("detail")}
            for f in analysis.get("findings", [])
        ],
        "event_date": analysis.get("event_date"),
        "scenes": {
            "before": scenes.get("before", {}).get("datetime") if isinstance(scenes.get("before"), dict) else None,
            "after": scenes.get("after", {}).get("datetime") if isinstance(scenes.get("after"), dict) else None,
        },
        "metrics": {
            "new_water_ratio": metrics.get("new_water_ratio"),
            "water_before_ratio": metrics.get("water_before_ratio"),
            "water_after_ratio": metrics.get("water_after_ratio"),
            "vegetation_loss_ratio": metrics.get("vegetation_loss_ratio"),
            "usable_pixel_ratio": metrics.get("usable_pixel_ratio"),
        },
        "flood_history": {
            "observation_count": frequency.get("observation_count"),
            "years_observed": frequency.get("years_observed"),
            "flood_years": frequency.get("flood_years"),
            "empirical_annual_flood_probability": frequency.get("empirical_annual_flood_probability"),
            "permanent_water_fraction": (frequency.get("pixel_classification") or {}).get("permanent_water_fraction"),
            "land_flood_prone_fraction": frequency.get("land_flood_prone_fraction"),
            "archive_start": frequency.get("archive_start"),
            "archive_end": frequency.get("archive_end"),
        },
        "terrain": {
            "elevation_m": terrain.get("elevation_m"),
            "near_sea_level_fraction": terrain.get("near_sea_level_fraction"),
            "low_lying_fraction": terrain.get("low_lying_fraction"),
            "mean_slope_percent": terrain.get("mean_slope_percent"),
            "drainage_assessment": terrain.get("drainage_assessment"),
        },
        "financial": {
            "expected_annual_loss": financial.get("expected_annual_loss"),
            "probable_maximum_loss": financial.get("probable_maximum_loss"),
            "premium_indication_annual": financial.get("premium_indication_annual"),
            "ten_year_expected_loss": financial.get("ten_year_expected_loss"),
            "loss_to_value_ratio": financial.get("loss_to_value_ratio"),
            "damage_ratio_per_event": financial.get("damage_ratio_per_event"),
            "assumptions": financial.get("assumptions", []),
        },
    }


def _narrative_prompt(brief: dict[str, Any]) -> str:
    sections = "\n".join(f"{i + 1}. {title}" for i, title in enumerate(REPORT_SECTIONS))
    return (
        "You are a senior flood-risk analyst writing for an underwriting committee. "
        "Write a complete narrative risk report in Markdown, 1800 to 3000 words, "
        "about the property described in the JSON evidence below.\n\n"
        "Rules you must follow strictly:\n"
        "- Use ONLY the facts in the JSON. Do not invent numbers, place names, events, "
        "or history. If a field is null or missing, say the data was not available.\n"
        "- Every quantitative claim must trace to a JSON field. Round sensibly.\n"
        "- Explain what each figure means for the decision, in plain professional English. "
        "The reader is financially literate but not a remote-sensing specialist.\n"
        "- Where the evidence is uncertain (cloud cover, few observations), say so plainly.\n"
        "- Do not exaggerate. A low-risk site should read as reassuring, not alarming.\n\n"
        f"Structure the report with these sections:\n{sections}\n\n"
        "Evidence JSON:\n"
        f"{json.dumps(brief, indent=2, default=str)}\n"
    )


def _post_json(url: str, body: dict[str, Any], headers: dict[str, str], timeout: int = 120) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _generate_with_anthropic(prompt: str, api_key: str, model: str) -> str:
    payload = _post_json(
        "https://api.anthropic.com/v1/messages",
        {
            "model": model,
            "max_tokens": 8192,
            "messages": [{"role": "user", "content": prompt}],
        },
        {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
    )
    return "\n".join(
        block.get("text", "") for block in payload["content"] if block.get("type") == "text"
    ).strip()


def _generate_with_openai(prompt: str, api_key: str, model: str) -> str:
    payload = _post_json(
        "https://api.openai.com/v1/chat/completions",
        {
            "model": model,
            "max_tokens": 8192,
            "temperature": 0.4,
            "messages": [{"role": "user", "content": prompt}],
        },
        {"Authorization": f"Bearer {api_key}"},
    )
    return str(payload["choices"][0]["message"]["content"]).strip()


def _generate_with_perplexity(prompt: str, api_key: str, model: str) -> str:
    payload = _post_json(
        "https://api.perplexity.ai/chat/completions",
        {
            "model": model,
            "temperature": 0.4,
            "messages": [{"role": "user", "content": prompt}],
        },
        {"Authorization": f"Bearer {api_key}"},
    )
    return str(payload["choices"][0]["message"]["content"]).strip()


def _generate_with_gemini(prompt: str, api_key: str, model: str, timeout: int = 90) -> str:
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 8192},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        GEMINI_ENDPOINT.format(model=model),
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    parts = payload["candidates"][0]["content"]["parts"]
    return "\n".join(part.get("text", "") for part in parts).strip()


# ---------------------------------------------------------------- local composer


def _fmt_money(value: Any) -> str:
    if value is None:
        return "not stated"
    return f"{float(value):,.0f}"


def _fmt_pct(value: Any, digits: int = 0) -> str:
    if value is None:
        return "unknown"
    return f"{float(value) * 100:.{digits}f}%"


def _compose_local_narrative(brief: dict[str, Any]) -> str:
    """Deterministic long-form report used when no LLM is configured.

    Same section structure as the Gemini path; the prose is templated but every
    sentence is driven by the analysis facts, and the fixed passages carry the
    methodology and interpretation guidance a committee reader actually needs.
    """
    name = brief.get("asset_name") or "the subject property"
    level = str(brief.get("risk_level") or "unrated").lower()
    score = brief.get("risk_score")
    history = brief.get("flood_history", {})
    terrain = brief.get("terrain", {})
    financial = brief.get("financial", {})
    metrics = brief.get("metrics", {})
    probability = history.get("empirical_annual_flood_probability")
    flood_years = history.get("flood_years") or []
    years_observed = history.get("years_observed") or []
    value = financial.get("expected_annual_loss")

    paragraphs: list[str] = [f"# Flood risk narrative report — {name}", ""]

    # 1. Executive summary
    paragraphs += ["## Executive summary", ""]
    summary = (
        f"This report assesses the flood exposure of {name} using direct satellite observation "
        f"rather than zone maps or modelled estimates. The analysis assigns the site a risk score "
        f"of {score if score is not None else 'n/a'} out of 100, which places it in the "
        f"**{level}** band. "
    )
    if probability is not None and years_observed:
        summary += (
            f"That judgment rests principally on the observed record: across {len(years_observed)} "
            f"years of imagery, flooding on land within the site boundary was detected in "
            f"{len(flood_years)} of them, an empirical annual flood probability of "
            f"{_fmt_pct(probability)}. "
        )
    if value is not None:
        summary += (
            f"Translated into financial terms, the expected flood loss is approximately "
            f"{_fmt_money(value)} per year, with a probable maximum loss of "
            f"{_fmt_money(financial.get('probable_maximum_loss'))} in a severe event."
        )
    paragraphs += [summary, ""]
    for reason in brief.get("risk_reasons") or []:
        paragraphs.append(f"- {reason}")
    paragraphs.append("")

    # 2. The asset and the question asked
    paragraphs += [
        "## The asset and the question asked",
        "",
        (
            f"The subject of this assessment is {name}"
            + (f", categorised as a {brief.get('asset_category')}" if brief.get("asset_category") else "")
            + (
                f" with a declared value of {_fmt_money(brief.get('asset_value'))}"
                if brief.get("asset_value")
                else ""
            )
            + ". The question this report answers is the one that matters before lending against, "
            "insuring, or leasing a property: does this specific site flood — not the district, "
            "not the flood zone it happens to fall inside, but the ground within its own boundary? "
            "Conventional screening answers that question with maps that may be years old and "
            "resolutions measured in kilometres. This assessment answers it by looking at the site "
            "itself, repeatedly, across a decade of satellite passes."
        ),
        "",
    ]

    # 3. Method
    paragraphs += [
        "## How the evidence was gathered",
        "",
        (
            "Three independent lines of evidence feed this assessment, and it is worth being "
            "precise about what each one is. The first is the **historical record**: the "
            "Sentinel-2 archive is sampled at regular intervals across roughly a decade, each "
            "scene is cloud-masked using its scene-classification layer, and water is detected "
            "with a per-scene adaptive threshold on the normalised difference water index rather "
            "than a fixed cutoff — reflectance varies between scenes, and a threshold tuned to "
            "each scene's own distribution is materially more reliable than a constant. Stacking "
            "those observations classifies every pixel by how often it has been seen wet: "
            "permanent water, seasonal water, occasionally flooded land, and dry land."
        ),
        "",
        (
            "The second line is **terrain**: the Copernicus GLO-30 digital elevation model gives "
            "the height and slope of every point on the site, which determines where arriving "
            "water goes and how quickly it leaves. The third is the **event window**: the "
            "clearest scenes immediately before and after the analysis date are compared "
            "pixel-by-pixel for new water, vegetation loss, and built-up change. The three lines "
            "are then blended with a deliberate asymmetry — a quiet event window is never allowed "
            "to overrule a bad history, because two dry photographs do not un-flood a site that "
            "the archive has repeatedly seen under water. The blended score is what appears in "
            "the executive summary, and each component is reported separately below so the "
            "committee can weigh them independently."
        ),
        "",
    ]

    # 4. Satellite record
    paragraphs += ["## What the satellite record shows", ""]
    if history.get("observation_count"):
        record = (
            f"Between {history.get('archive_start', 'the start of the archive')} and "
            f"{history.get('archive_end', 'the analysis date')}, {history['observation_count']} "
            f"usable cloud-free observations of the site were retrieved from the Sentinel-2 "
            f"archive, spanning the years {', '.join(years_observed)}. Every pixel in the site was "
            f"classified by how often it has been observed under water. "
        )
        permanent = history.get("permanent_water_fraction")
        if permanent is not None:
            record += (
                f"Approximately {_fmt_pct(permanent)} of the observed area is permanent water — "
                f"sea, river, or standing water bodies that are wet in essentially every "
                f"observation. This matters because permanent water is not flooding: a site beside "
                f"a river is not 'flooded' by the river being there. The analysis therefore "
                f"excludes permanent water entirely and asks how often the *land* goes under. "
            )
        prone = history.get("land_flood_prone_fraction")
        if prone is not None:
            record += (
                f"On that basis, {_fmt_pct(prone)} of the site's land has been observed wet at "
                f"least occasionally across the record. "
            )
        if flood_years:
            record += (
                f"Meaningful flooding on land was detected in the years {', '.join(flood_years)} — "
                f"{len(flood_years)} of the {len(years_observed)} years observed, which is the "
                f"basis of the {_fmt_pct(probability)} annual flood probability used throughout "
                f"this report. This is an observed frequency, not a model output: it counts the "
                f"years in which the satellite actually saw water standing on this land."
            )
        else:
            record += (
                "No year in the observed record shows meaningful flooding on the site's land. "
                "That is a genuinely reassuring finding, subject to the record-length caveats in "
                "the data-quality section below."
            )
        paragraphs += [record, ""]
        if probability is not None:
            paragraphs += [
                (
                    f"It is worth pausing on what a {_fmt_pct(probability)} annual flood "
                    "probability means in decision terms. This is not a modelled return period "
                    "borrowed from a regional study; it is the fraction of observed years in "
                    "which this specific site's land was seen under water. Over a ten-year loan "
                    "or lease, the expected number of flood years is simply ten times that "
                    "probability. A committee pricing a decade of exposure should therefore "
                    "expect flooding to be a recurring operating condition of the site when the "
                    "probability is high, and a genuine tail event when it is low — and the "
                    "difference between those two readings is the difference between a covenant "
                    "and a contingency."
                ),
                "",
            ]
    else:
        paragraphs += [
            (
                "A multi-year archive sample could not be assembled for this site — typically "
                "because of persistent cloud cover or a gap in archive coverage. The assessment "
                "therefore rests on the event-window comparison and terrain analysis alone, and "
                "should be read with correspondingly more caution."
            ),
            "",
        ]

    # 4. Terrain
    paragraphs += ["## Terrain and drainage", ""]
    elevation = terrain.get("elevation_m") or {}
    if elevation:
        terrain_text = (
            f"Elevation across the site, taken from the Copernicus GLO-30 digital elevation "
            f"model, ranges from {elevation.get('min', '?')} m to {elevation.get('max', '?')} m. "
        )
        near_sea = terrain.get("near_sea_level_fraction")
        if near_sea:
            terrain_text += (
                f"About {_fmt_pct(near_sea)} of the site lies within two metres of sea level, "
                f"ground where water arriving by tide, surge, or rainfall has nowhere to drain by "
                f"gravity. "
            )
        low_lying = terrain.get("low_lying_fraction")
        if low_lying:
            terrain_text += (
                f"{_fmt_pct(low_lying)} sits in locally low-lying pockets relative to the "
                f"surrounding ground — the places water finds first and leaves last. "
            )
        if terrain.get("drainage_assessment"):
            terrain_text += str(terrain["drainage_assessment"])
        paragraphs += [
            terrain_text,
            "",
            (
                "Terrain matters to the financial figures as much as to the physical picture. "
                "Ground near sea level cannot drain by gravity, so the same flood stands longer "
                "and does more damage; locally low pockets concentrate water onto exactly the "
                "footprint where stock and plant usually sit; and flat sites shed water slowly "
                "even when they are not low. Each of these conditions, where observed, raises "
                "the damage ratio applied per flood event in the loss model below — the "
                "adjustments are listed among the model assumptions so they can be audited "
                "line by line."
            ),
            "",
        ]
    else:
        paragraphs += [
            "Digital elevation data was not available for this run, so terrain adjustments were "
            "not applied to the damage model. Where terrain is unknown, the financial figures "
            "below are, if anything, conservative in the wrong direction for very low-lying sites.",
            "",
        ]

    # 5. Event window
    paragraphs += ["## The event window in detail", ""]
    new_water = metrics.get("new_water_ratio")
    scenes = brief.get("scenes", {})
    event_text = ""
    if scenes.get("before") and scenes.get("after"):
        event_text += (
            f"For the event window itself, the clearest scene before "
            f"({str(scenes['before'])[:10]}) was compared against the clearest scene after "
            f"({str(scenes['after'])[:10]}). "
        )
    if new_water is not None:
        if new_water > 0.005:
            event_text += (
                f"New water — water present in the after scene on ground that was dry before, and "
                f"that is not part of the permanent water mask — covers {_fmt_pct(new_water, 1)} "
                f"of the analysed area. "
            )
        else:
            event_text += (
                "No significant new water was detected between the two scenes: the event window "
                "itself was quiet. "
            )
    if brief.get("imagery_legend"):
        event_text += (
            "The report's satellite images carry standard markings: a yellow crosshair pins the "
            "asset's exact location at the centre of the analysed area; a red tint on the flood "
            "overlay marks new water — pixels wet after the event that were dry before, with "
            "permanent water excluded; on the water-occurrence map, deep blue is permanent water "
            "(the sea being the sea, not a flood) and the yellow-to-red ramp grades flood-prone "
            "land by how often the archive has actually seen it under water. "
        )
    event_text += (
        "A quiet window is deliberately *not* allowed to overrule the historical record: a site "
        "that has flooded repeatedly does not become low-risk because two particular photographs "
        "were dry. The final score is floored by the multi-year history, which is why the "
        "headline risk band can be higher than the event window alone would suggest."
    )
    paragraphs += [event_text, ""]
    for finding in brief.get("findings") or []:
        if finding.get("title") and finding.get("detail"):
            paragraphs += [f"**{finding['title']}.** {finding['detail']}", ""]

    # 6. Financial interpretation
    paragraphs += ["## Financial interpretation", ""]
    if financial.get("expected_annual_loss") is not None:
        fin_text = (
            f"The financial model multiplies three quantities, each grounded in the evidence "
            f"above: the observed annual flood probability ({_fmt_pct(probability)}), a damage "
            f"ratio per flood event ({_fmt_pct(financial.get('damage_ratio_per_event'), 1)} of "
            f"asset value, adjusted for terrain and asset category), and the declared asset value "
            f"({_fmt_money(brief.get('asset_value'))}). The result is an expected annual loss of "
            f"{_fmt_money(financial['expected_annual_loss'])} — "
            f"{_fmt_pct(financial.get('loss_to_value_ratio'), 2)} of the asset's value, every "
            f"year, on average. Over a ten-year hold this compounds to roughly "
            f"{_fmt_money(financial.get('ten_year_expected_loss'))}. "
            f"The probable maximum loss — a severe event at two-and-a-half times typical damage, "
            f"capped at 85% of value — is {_fmt_money(financial.get('probable_maximum_loss'))}. "
            f"As a pure-premium indication with a standard 1.5x loading, flood cover for this "
            f"site should price near {_fmt_money(financial.get('premium_indication_annual'))} "
            f"per year; a materially cheaper quote implies the underwriter has not seen this "
            f"history, and a materially dearer one deserves negotiation."
        )
        paragraphs += [
            fin_text,
            "",
            (
                "How should these figures be used? The expected annual loss is a budgeting "
                "number: it is what flood should cost this site per year averaged over many "
                "years, and it belongs in any hold-period cash-flow model as a real operating "
                "cost. The probable maximum loss is a capital number: it sizes the deductible, "
                "the reinsurance layer, or the equity cushion that must survive a bad year. The "
                "premium indication is a negotiating number: it is what the observed history "
                "supports, independent of what the market happens to quote this season. Treating "
                "the three as interchangeable is the most common way screening figures get "
                "misused; they answer different questions."
            ),
            "",
        ]
        if financial.get("assumptions"):
            paragraphs += ["The model's assumptions, stated for audit:", ""]
            for assumption in financial["assumptions"]:
                paragraphs.append(f"- {assumption}")
            paragraphs.append("")
    else:
        paragraphs += [
            "No asset value was supplied, so the loss model was not run. Supplying a replacement "
            "or collateral value converts the physical findings above into expected annual loss, "
            "probable maximum loss, and an indicative premium.",
            "",
        ]

    # 7. Data quality
    usable = metrics.get("usable_pixel_ratio")
    paragraphs += [
        "## Data quality and limitations",
        "",
        (
            (
                f"In the event-window scenes, {_fmt_pct(usable)} of pixels were usable after cloud "
                f"masking. "
                if usable is not None
                else ""
            )
            + "Three limitations should be kept in view. First, optical satellites cannot see "
            "through cloud, so the archive record undersamples the monsoon weeks in which floods "
            "are likeliest; observed flood frequencies are therefore more likely to understate "
            "than overstate the truth. Second, a decade is a meaningful record but not a long "
            "one for tail events — a site with no observed flooding can still hold a one-in-fifty-"
            "year exposure. Third, the financial model is an indicative screening tool built on "
            "published vulnerability relationships, not a site-specific hydraulic study; its "
            "assumptions are listed above precisely so they can be challenged. None of these "
            "limitations are unique to this method — they are the same uncertainties that zone "
            "maps and desk models carry silently. Here they are stated."
        ),
        "",
    ]

    # 8. Recommendation
    recommendation = {
        "severe": (
            "Treat this site as a decline-or-reprice case. The observed record shows flooding as "
            "a recurring feature of the site, not a tail risk. If the transaction proceeds, it "
            "should carry flood-specific terms: elevated deductibles, stock stored above grade, "
            "and a verified drainage and defence inspection before binding."
        ),
        "high": (
            "Refer this site for manual underwriting review before lending against, insuring, or "
            "leasing it. The evidence supports proceeding only with flood-aware terms and pricing "
            "no lower than the indicative premium above. An on-site drainage inspection would "
            "materially sharpen the picture."
        ),
        "moderate": (
            "This site is insurable and financeable on standard terms with eyes open: keep it "
            "under monitoring so that a change in its observed behaviour raises an alert, and "
            "revisit terms at renewal rather than assuming stasis."
        ),
        "low": (
            "The observed record gives no satellite-derived reason to load this site for flood. "
            "Standard terms are supportable. The residual value of monitoring is cheap insurance "
            "against the record-length limitation noted above."
        ),
    }.get(level, "The evidence was insufficient for a firm recommendation; treat as unrated.")
    paragraphs += [
        "## Recommendation",
        "",
        recommendation,
        "",
        (
            "Whatever the decision, this site's risk should be treated as a time series rather "
            "than a snapshot. The observed record is re-measurable at will: enabling continuous "
            "monitoring re-scans the site on a schedule, compares each scan against the last "
            "snapshot, and raises an alert the moment the risk level shifts or the score moves "
            "materially. Coastal defence works, upstream construction, and drainage failures all "
            "show up in the imagery long before they show up in a renewal questionnaire, and the "
            "cost of watching is negligible next to the cost of the surprise."
        ),
        "",
        (
            "*This report was generated from direct satellite observation of the site (Sentinel-2 "
            "archive, Copernicus GLO-30 elevation) by SatRisk. It is a screening "
            "instrument: it makes the flood question empirical, and it makes its own assumptions "
            "auditable.*"
        ),
    ]

    return "\n".join(paragraphs)
