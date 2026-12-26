import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const tmp = mkdtempSync(join(tmpdir(), "twiggy-voice-test-"));
try {
  const out = buildSync({
    entryPoints: ["src/voice/speechUtils.ts"],
    bundle: true,
    format: "esm",
    platform: "node",
    write: false,
  });
  const outfile = join(tmp, "speechUtils.mjs");
  writeFileSync(outfile, out.outputFiles[0].text, "utf8");
  const mod = await import(pathToFileURL(outfile).href);

  // 1. Speech error mapping
  assert.match(mod.mapSpeechError("not-allowed"), /permission was denied/i);
  assert.match(mod.mapSpeechError("no-speech"), /no speech detected/i);
  assert.match(mod.mapSpeechError("audio-capture"), /no working microphone/i);
  assert.match(mod.mapSpeechError("network"), /network error/i);
  assert.match(mod.mapSpeechError("language-not-supported"), /not supported/i);
  assert.equal(mod.mapSpeechError("aborted"), "");

  // 2. Unclear transcript detection
  assert.equal(mod.isUnclearTranscript(""), true);
  assert.equal(mod.isUnclearTranscript("..."), true);
  assert.equal(mod.isUnclearTranscript("um"), true);
  assert.equal(mod.isUnclearTranscript("a"), true);
  assert.equal(mod.isUnclearTranscript("Find veg restaurants"), false);
  assert.equal(mod.isUnclearTranscript("తెలుగు food"), false);

  // 3. Ambiguous confirmation speech (English + Telugu)
  assert.equal(mod.isAmbiguousConfirmationSpeech("yes"), true);
  assert.equal(mod.isAmbiguousConfirmationSpeech("OK."), true);
  assert.equal(mod.isAmbiguousConfirmationSpeech("avunu"), true);
  assert.equal(mod.isAmbiguousConfirmationSpeech("sare"), true);
  assert.equal(mod.isAmbiguousConfirmationSpeech("Find Chinese restaurants"), false);

  // 4. Speech text formatting & technical-error suppression
  assert.equal(mod.formatSpeechText('{"detail":"error"}'), "");
  assert.equal(mod.formatSpeechText("**Total**: ₹368"), "Total: 368 rupees");
  const longText = "Fresh biryani option. ".repeat(40);
  const clipped = mod.formatSpeechText(longText, 180);
  assert.ok(clipped.length < 240);
  assert.match(clipped, /check the screen/i);

  // 5. Order preview speech includes items, quantities, prices, delivery fee, total, >2000 & allergy notes
  const previewSpeech = mod.buildOrderPreviewSpeech({
    confirmation_id: "c1",
    expires_at: new Date().toISOString(),
    restaurant_id: "R001",
    restaurant_name: "Chaat Hub 1",
    delivery_address: "12 MG Road",
    items: [
      { dish_id: "D0001", dish_name: "Mysore Masala Dosa", unit_price: 343, quantity: 7, line_total: 2401 },
    ],
    subtotal: 2401,
    delivery_fee: 66,
    total_amount: 2467,
    distance_km: 8.1,
    travel_minutes: 20,
    prep_minutes: 10,
    eta_minutes: 30,
    eta_available: true,
    eta_note: "",
    budget_limit: 500,
    budget_exceeded: true,
    high_value_order: true,
    warnings: ["cross-contamination risks are not verified"],
    requires_explicit_confirmation: true,
  });
  assert.match(previewSpeech, /7 Mysore Masala Dosa/);
  assert.match(previewSpeech, /343 rupees each/);
  assert.match(previewSpeech, /Delivery fee is 66 rupees/);
  assert.match(previewSpeech, /Final total is 2467 rupees/);
  assert.match(previewSpeech, /exceeds 2000 rupees/);
  assert.match(previewSpeech, /cross-contamination/i);
  assert.match(previewSpeech, /Confirm and Place Order/);

  // 6. Diagnostic root-cause no-speech messages
  assert.match(
    mod.buildNoSpeechMessage({
      audioStarted: false,
      soundStarted: false,
      speechStarted: false,
      resultReceived: false,
      peakAudioLevel: null,
      lang: "en-IN",
    }),
    /did not start audio capture/i,
  );
  assert.match(
    mod.buildNoSpeechMessage({
      audioStarted: true,
      soundStarted: false,
      speechStarted: false,
      resultReceived: false,
      peakAudioLevel: 0.002,
      lang: "en-IN",
    }),
    /almost no audio signal/i,
  );
  assert.match(
    mod.buildNoSpeechMessage({
      audioStarted: true,
      soundStarted: true,
      speechStarted: true,
      resultReceived: false,
      peakAudioLevel: 0.4,
      lang: "te-IN",
    }),
    /no recognized text for te-IN/i,
  );
  assert.match(
    mod.buildNoSpeechMessage({
      audioStarted: true,
      soundStarted: true,
      speechStarted: false,
      resultReceived: false,
      peakAudioLevel: 0.25,
      lang: "en-IN",
    }),
    /Sound was detected/i,
  );
  assert.match(
    mod.buildNoSpeechMessage({
      audioStarted: true,
      soundStarted: false,
      speechStarted: false,
      resultReceived: false,
      peakAudioLevel: null,
      lang: "en-IN",
      timedOut: true,
    }),
    /before the listening timeout/i,
  );

  console.log("ALL 6 SPEECH UTILS TEST GROUPS PASSED");
} finally {
  rmSync(tmp, { recursive: true, force: true });
}
