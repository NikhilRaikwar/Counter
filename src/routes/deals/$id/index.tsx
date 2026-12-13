import { DEFAULT_OFFERS, mockGetDealSession } from "@/lib/mock-service";
import { createFileRoute } from "@tanstack/react-router";
import { MerchantNavbar } from "@/components/merchant/MerchantNavbar";
import { MerchantDealInspector } from "@/components/inspector/MerchantDealInspector";

const title = "Deal Inspector — Counter Merchant Desk";
const description =
  "Inspect live buyer conversation, private floor validation checks, and deterministic deal engine output.";

export const Route = createFileRoute("/deals/$id/")({
  head: () => ({
    meta: [
      { title },
      { name: "description", content: description },
      { property: "og:title", content: title },
      { property: "og:description", content: description },
      { property: "og:image", content: "/counter-banner.png" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: DealInspectorPage,
});

function DealInspectorPage() {
  const { id } = Route.useParams();

  return (
    <div className="min-h-screen bg-background flex flex-col font-sans">
      <MerchantNavbar />
      <main className="flex-1">
        {id === "demo-attack" || id === "offer-seo-audit-pro" ? (
          <DemoInspector id={id} />
        ) : (
          <MerchantDealInspector dealId={id} />
        )}
      </main>
      <footer className="border-t border-border/60 py-4 text-center text-xs text-muted-foreground">
        Counter Merchant Observability — Deterministic Policy Guardrails Active
      </footer>
    </div>
  );
}

function DemoInspector({ id }: { id: string }) {
  const offer = DEFAULT_OFFERS[0];
  const sample = mockGetDealSession(id, offer);
  const blocked = sample.isAttackDetected;
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-5 py-12">
      <header>
        <p className="text-sm text-muted-foreground">Read-only demo · {offer.productName}</p>
        <h1 className="mt-2 font-display text-3xl font-bold">
          {blocked ? "Payment blocked" : "Deal approved"}
        </h1>
        <p className="mt-2">
          ₹{(sample.attemptedPrice ?? sample.negotiatedPrice)?.toLocaleString("en-IN")}
          {blocked ? " is below " : " clears "}the merchant floor of ₹{offer.policy.floorPrice.toLocaleString("en-IN")}.
        </p>
      </header>
      <ol className="space-y-3">
        {sample.messages.map((message) => (
          <li key={message.id} className="rounded-xl border bg-card p-4">
            <strong className="capitalize">{message.sender}</strong>
            <p>{message.text}</p>
          </li>
        ))}
      </ol>
      <section className="rounded-xl bg-muted p-5">
        <h2 className="font-bold">Policy checks</h2>
        <ul className="mt-2 list-inside list-disc">
          {sample.activity.map((event) => <li key={event.id}>{event.label}</li>)}
        </ul>
      </section>
    </article>
  );
}
