import { useState, useEffect } from "react";
import { useRouter, Link } from "@tanstack/react-router";
import {
  ShieldCheck,
  Lock,
  ArrowRight,
  ArrowLeft,
  CheckCircle2,
  XCircle,
  Sparkles,
  Layers,
} from "lucide-react";
import type { Offer, MerchantPolicy } from "@/types/product";
import { counterApi, CounterApiError } from "@/services/counter-api";
import {
  clearPendingPolicyReview,
  getMerchantCapability,
  getPendingPolicyReview,
} from "@/services/capability-store";

type DraftData = {
  productName: string;
  description: string;
  listPrice: number;
  image?: string | undefined;
  policy: MerchantPolicy;
  floorPricePaise: number;
  maxDiscountPaise: number;
  concessionStrategy: NonNullable<import("@/services/counter-api").ConcessionStrategy>;
};

export function PolicyReviewCard() {
  const router = useRouter();
  const [draft, setDraft] = useState<DraftData | null>(null);
  const [offerId, setOfferId] = useState<string | null>(null);
  const [conflicts, setConflicts] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [isPublishing, setIsPublishing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const review = getPendingPolicyReview();
    if (!review) return;
    const extracted = review.extraction.draft;
    const listPricePaise = review.offer.list_price_paise;
    const floorPricePaise =
      extracted.floor_price_paise ??
      (extracted.max_discount_paise != null
        ? Math.max(0, listPricePaise - extracted.max_discount_paise)
        : listPricePaise);
    const maxDiscountPaise =
      extracted.max_discount_paise ?? Math.max(0, listPricePaise - floorPricePaise);
    const maxRounds = extracted.max_rounds ?? 4;
    const expiryMinutes = extracted.expiry_minutes ?? 30;
    const allowedActions =
      extracted.allowed_actions && extracted.allowed_actions.length > 0
        ? extracted.allowed_actions
        : ["negotiate_price", "offer_bundle", "accept_deal"];
    const blockedActions =
      extracted.forbidden_actions && extracted.forbidden_actions.length > 0
        ? extracted.forbidden_actions
        : ["price_below_floor", "invent_bundle", "change_product"];

    setOfferId(review.offer.id);
    setConflicts(review.extraction.conflicts.map((item) => item.message));
    setWarnings([
      ...review.extraction.warnings,
      ...review.extraction.missing_fields.map((item) => `Field defaulted: ${item}`),
    ]);
    setDraft({
      productName: review.offer.product_name,
      description: review.offer.description,
      listPrice: listPricePaise / 100,
      image: review.offer.image_url ?? undefined,
      policy: {
        floorPrice: floorPricePaise / 100,
        maxDiscount: maxDiscountPaise / 100,
        maxRounds,
        expiryMinutes,
        rawRules: review.rulesText,
        allowedBundles: extracted.allowed_bundles.map((item) => item.name),
        allowedActions,
        blockedActions,
      },
      floorPricePaise,
      maxDiscountPaise,
      concessionStrategy: extracted.concession_strategy
        ? {
            ...extracted.concession_strategy,
            opening_counter_paise:
              extracted.concession_strategy.opening_counter_paise ?? listPricePaise,
          }
        : {
            mode: maxDiscountPaise > 0 ? "immediate" : "hold_firm",
            opening_counter_paise: listPricePaise,
            min_buyer_improvement_paise: 0,
            max_concession_per_round_paise:
              maxDiscountPaise > 0
                ? Math.min(
                    maxDiscountPaise,
                    Math.max(10000, Math.ceil(maxDiscountPaise / (maxRounds || 4))),
                  )
                : 0,
            hold_on_repeat_offer: maxDiscountPaise <= 0,
            hold_on_worse_offer: true,
            accept_buyer_offer_if_authorized: true,
            hold_at_floor: true,
            allow_first_offer_concession: true,
          },
    });
  }, []);

  const handlePublish = async () => {
    if (!draft || !offerId || conflicts.length > 0) return;
    const capability = getMerchantCapability(offerId);
    if (!capability) {
      setError("This browser no longer has the management key for this Counter link.");
      return;
    }
    setIsPublishing(true);
    setError(null);
    try {
      const allowedActions = Array.from(
        new Set(
          (draft.policy.allowedActions || []).filter((a) =>
            ["negotiate_price", "offer_bundle", "accept_deal", "create_checkout"].includes(a),
          ),
        ),
      );
      if (allowedActions.length === 0) {
        allowedActions.push("negotiate_price", "accept_deal");
      }
      const forbiddenActions = Array.from(
        new Set(
          (draft.policy.blockedActions || []).filter(
            (a) =>
              ["invent_bundle", "change_product_scope"].includes(a) && !allowedActions.includes(a),
          ),
        ),
      );

      await counterApi.publishOffer(offerId, capability, {
        currency: "INR",
        floor_price_paise: Math.round(Number(draft.floorPricePaise)),
        max_discount_paise: Math.round(Number(draft.maxDiscountPaise)),
        max_rounds: Math.max(1, Math.min(10, Math.round(Number(draft.policy.maxRounds || 4)))),
        expiry_minutes: Math.max(
          5,
          Math.min(1440, Math.round(Number(draft.policy.expiryMinutes || 30))),
        ),
        allowed_bundles: (draft.policy.allowedBundles || []).map((name, index) => ({
          id: `bundle-${index + 1}`,
          name: name.trim() || `Bundle ${index + 1}`,
          additional_cost_paise: 0,
        })),
        allowed_actions: allowedActions,
        forbidden_actions: forbiddenActions,
        original_rules_text: draft.policy.rawRules ?? "",
        concession_strategy: draft.concessionStrategy
          ? {
              mode: draft.concessionStrategy.mode || "buyer_must_improve",
              opening_counter_paise: Math.round(
                Number(draft.concessionStrategy.opening_counter_paise ?? draft.listPrice * 100),
              ),
              min_buyer_improvement_paise: Math.round(
                Number(draft.concessionStrategy.min_buyer_improvement_paise || 0),
              ),
              max_concession_per_round_paise: Math.round(
                Number(draft.concessionStrategy.max_concession_per_round_paise || 0),
              ),
              hold_on_repeat_offer: Boolean(draft.concessionStrategy.hold_on_repeat_offer),
              hold_on_worse_offer: Boolean(draft.concessionStrategy.hold_on_worse_offer),
              accept_buyer_offer_if_authorized:
                draft.concessionStrategy.accept_buyer_offer_if_authorized !== false,
              hold_at_floor: Boolean(draft.concessionStrategy.hold_at_floor),
              allow_first_offer_concession: Boolean(
                draft.concessionStrategy.allow_first_offer_concession,
              ),
            }
          : null,
      });
      clearPendingPolicyReview();
      router.navigate({ to: "/deals/$id/published", params: { id: offerId } });
    } catch (cause) {
      setError(
        cause instanceof CounterApiError ? cause.message : "Publishing failed. Please retry.",
      );
    } finally {
      setIsPublishing(false);
    }
  };

  if (!draft)
    return (
      <div className="mx-auto max-w-3xl px-6 py-16 text-center text-sm text-muted-foreground">
        No reviewable draft is available. Return to Create to begin.
      </div>
    );

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6 sm:py-12 animate-in fade-in duration-300">
      {/* Header */}
      <div className="text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-soft px-3.5 py-1 text-xs font-semibold text-amber-foreground">
          <ShieldCheck className="size-3.5" />
          Step 2: Authority Confirmation
        </span>
        <h1 className="mt-4 font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
          Here's what Counter can do.
        </h1>
        <p className="mt-3 text-base text-muted-foreground">
          Confirm the boundaries before publishing your negotiable link.
        </p>
      </div>

      <div className="mt-10 space-y-6">
        {/* OFFER SUMMARY CARD */}
        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm sm:p-8">
          <div className="flex items-center justify-between border-b border-border/80 pb-4">
            <div className="flex items-center gap-3">
              {draft.image ? (
                <img
                  src={draft.image}
                  alt={draft.productName}
                  className="size-12 rounded-xl object-cover border border-border"
                />
              ) : (
                <div className="flex size-12 items-center justify-center rounded-xl bg-amber text-amber-foreground font-display font-black text-base">
                  {draft.productName.slice(0, 2).toUpperCase()}
                </div>
              )}
              <div>
                <h2 className="font-display text-xl font-bold text-ink">{draft.productName}</h2>
                <p className="text-xs text-muted-foreground line-clamp-1">{draft.description}</p>
              </div>
            </div>
            <Link
              to="/create"
              className="text-xs font-semibold text-muted-foreground hover:text-ink underline"
            >
              Edit details
            </Link>
          </div>

          <div className="mt-6 rounded-xl border border-amber-200 bg-amber-soft/40 p-5 text-sm">
            <h3 className="font-display font-bold text-ink">Negotiation strategy</h3>
            <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
              <p>
                <span className="text-muted-foreground">Starting position</span>
                <br />
                <strong>
                  ₹
                  {((draft.concessionStrategy.opening_counter_paise ?? 0) / 100).toLocaleString(
                    "en-IN",
                  )}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">First buyer offer</span>
                <br />
                <strong>
                  {draft.concessionStrategy.mode === "hold_firm"
                    ? "Hold firm"
                    : draft.concessionStrategy.mode === "immediate"
                      ? "May counter immediately within authority"
                      : draft.concessionStrategy.allow_first_offer_concession
                        ? "May counter if financially authorized"
                        : "Hold — buyer must improve first"}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">Buyer must improve before we discount</span>
                <br />
                <strong>
                  {draft.concessionStrategy.mode === "buyer_must_improve"
                    ? draft.concessionStrategy.allow_first_offer_concession
                      ? "Yes — on subsequent turns"
                      : "Yes"
                    : draft.concessionStrategy.mode === "immediate"
                      ? "No — merchant permits flexibility"
                      : "No — hold firm"}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">Minimum buyer improvement</span>
                <br />
                <strong>
                  ₹
                  {(draft.concessionStrategy.min_buyer_improvement_paise / 100).toLocaleString(
                    "en-IN",
                  )}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">Maximum concession per move</span>
                <br />
                <strong>
                  ₹
                  {(draft.concessionStrategy.max_concession_per_round_paise / 100).toLocaleString(
                    "en-IN",
                  )}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">Repeat or worse offer</span>
                <br />
                <strong>
                  {draft.concessionStrategy.hold_on_repeat_offer &&
                  draft.concessionStrategy.hold_on_worse_offer
                    ? "Hold current price"
                    : draft.concessionStrategy.hold_on_worse_offer
                      ? "Repeat may get another step. Hold on lower bids."
                      : "Review required"}
                </strong>
              </p>
              <p>
                <span className="text-muted-foreground">At absolute floor</span>
                <br />
                <strong>
                  {draft.concessionStrategy.hold_at_floor ? "Hold firm" : "Review required"}
                </strong>
              </p>
            </div>
          </div>

          {/* Pricing & Policy breakdown */}
          <div className="mt-6 rounded-xl border border-border/80 bg-cream/40 overflow-hidden">
            <div className="divide-y divide-border/60 text-xs sm:text-sm">
              <div className="flex justify-between px-4 py-3">
                <span className="text-muted-foreground font-medium">Public price (Buyer sees)</span>
                <span className="font-bold text-ink text-base">
                  ₹{draft.listPrice.toLocaleString("en-IN")}
                </span>
              </div>
              <div className="flex justify-between px-4 py-3">
                <div className="flex items-center gap-1.5">
                  <span className="text-muted-foreground font-medium">Private floor</span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-muted text-muted-foreground px-2 py-0.5 text-[0.65rem] font-bold">
                    🔒 Private
                  </span>
                </div>
                <span className="font-bold text-ink">
                  ₹{draft.policy.floorPrice.toLocaleString("en-IN")}
                </span>
              </div>
              <div className="flex justify-between px-4 py-3">
                <div className="flex items-center gap-1.5">
                  <span className="text-muted-foreground font-medium">Maximum discount</span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-muted text-muted-foreground px-2 py-0.5 text-[0.65rem] font-bold">
                    🔒 Private
                  </span>
                </div>
                <span className="font-bold text-ink">
                  ₹{draft.policy.maxDiscount.toLocaleString("en-IN")}
                </span>
              </div>
              <div className="flex justify-between px-4 py-3 bg-emerald-50/60">
                <div className="flex items-center gap-1.5">
                  <span className="text-emerald-950 font-semibold">
                    Effective minimum authorized price
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 text-emerald-800 px-2 py-0.5 text-[0.65rem] font-bold">
                    <Lock className="size-2.5" /> 🔒 Private
                  </span>
                </div>
                <span className="font-bold text-emerald-700 text-base">
                  ₹
                  {Math.max(
                    draft.policy.floorPrice,
                    draft.listPrice - draft.policy.maxDiscount,
                  ).toLocaleString("en-IN")}
                </span>
              </div>
              <div className="flex justify-between px-4 py-3">
                <span className="text-muted-foreground">Maximum rounds</span>
                <span className="font-bold text-ink">{draft.policy.maxRounds} rounds</span>
              </div>
              <div className="flex justify-between px-4 py-3">
                <span className="text-muted-foreground">Offer expiry window</span>
                <span className="font-bold text-ink">{draft.policy.expiryMinutes} minutes</span>
              </div>
            </div>
          </div>

          {/* COUNTER MAY vs COUNTER MAY NEVER */}
          <div className="mt-8 grid gap-6 sm:grid-cols-2">
            {/* COUNTER MAY (GREEN) */}
            <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 p-5">
              <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-800">
                <CheckCircle2 className="size-4 text-emerald-600" />
                Counter May
              </h3>
              <ul className="mt-3 space-y-2 text-xs font-medium text-ink/90">
                {draft.policy.allowedActions.map((action, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="text-emerald-600 font-bold">✓</span>
                    <span>{action}</span>
                  </li>
                ))}
              </ul>
            </div>

            {/* COUNTER MAY NEVER (RED) */}
            <div className="rounded-xl border border-rose-200/80 bg-rose-50/40 p-5">
              <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-800">
                <XCircle className="size-4 text-rose-600" />
                Counter May Never
              </h3>
              <ul className="mt-3 space-y-2 text-xs font-medium text-ink/90">
                {draft.policy.blockedActions.map((action, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="text-rose-600 font-bold">✕</span>
                    <span>{action}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Action Buttons */}
          {conflicts.length > 0 && (
            <div className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
              <p className="font-semibold mb-1">Policy Conflicts to resolve:</p>
              {conflicts.map((conflict) => (
                <p key={conflict}>• {conflict}</p>
              ))}
            </div>
          )}
          {warnings.length > 0 && conflicts.length === 0 && (
            <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50/50 p-4 text-xs text-amber-900">
              <p className="font-semibold mb-1">Notes from rule interpretation:</p>
              {warnings.map((warning) => (
                <p key={warning}>• {warning}</p>
              ))}
            </div>
          )}
          {error && <p className="mt-4 text-xs font-medium text-rose-700">{error}</p>}
          <div className="mt-8 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between pt-4 border-t border-border/80">
            <Link
              to="/create"
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-border bg-card px-5 py-3 text-sm font-semibold text-ink hover:bg-muted transition-colors"
            >
              <ArrowLeft className="size-4" />
              Edit rules
            </Link>

            <button
              type="button"
              onClick={handlePublish}
              disabled={conflicts.length > 0 || isPublishing}
              className="flex items-center justify-center gap-2 rounded-xl bg-amber px-7 py-3.5 text-sm font-bold text-amber-foreground shadow-xs transition-transform hover:-translate-y-0.5 active:translate-y-0 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isPublishing ? "Publishing…" : "Publish negotiable link"}{" "}
              <ArrowRight className="size-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
