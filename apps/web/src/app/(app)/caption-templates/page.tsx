import { Suspense } from "react";
import type { Metadata } from "next";
import type { CaptionStyle } from "@cliprush/api-contracts";
import { CaptionPreview } from "@/components/captions/caption-preview";
import { DeleteTemplateButton } from "@/components/captions/delete-template-button";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CAPTION_PRESETS } from "@/lib/captions/presets";
import { listCaptionTemplates } from "@/lib/data/clips";

export const metadata: Metadata = { title: "Caption Templates" };

export default function CaptionTemplatesPage() {
  return (
    <>
      <PageHeader
        title="Caption templates"
        description="Built-in presets and the looks your workspace saved. Save a new one from any short's caption settings."
      />
      <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
        <Templates />
      </Suspense>
    </>
  );
}

function StyleFacts({ style }: { style: CaptionStyle }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
      <dt className="text-muted-foreground">Size</dt>
      <dd>{style.fontSize}px</dd>
      <dt className="text-muted-foreground">Position</dt>
      <dd className="capitalize">{style.position}</dd>
      <dt className="text-muted-foreground">Animation</dt>
      <dd className="capitalize">{style.animation}</dd>
      <dt className="text-muted-foreground">Outline</dt>
      <dd>{style.outlineWidth}px</dd>
    </dl>
  );
}

async function Templates() {
  const { source, data: templates } = await listCaptionTemplates();
  const own = templates.filter((t) => !t.isSystem);
  const descriptions = new Map(CAPTION_PRESETS.map((p) => [p.key, p.description]));
  const system = templates.filter((t) => t.isSystem);
  return (
    <div className="space-y-10">
      <section className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight">Your templates</h2>
        {own.length === 0 ? (
          <Card>
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              {source === "mock"
                ? "Saving templates needs Supabase. Configure it first."
                : "No saved templates yet. Open a short, style its captions, then use Save this look as a template."}
            </CardContent>
          </Card>
        ) : (
          <ul className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {own.map((t) => (
              <li key={t.id}>
                <Card className="h-full">
                  <CardHeader className="flex flex-row items-start justify-between gap-2">
                    <CardTitle>{t.name}</CardTitle>
                    <DeleteTemplateButton templateId={t.id} name={t.name} />
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <CaptionPreview text="Five stars on the bridge" style={t.style} heightPx={360} />
                    <StyleFacts style={t.style} />
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight">Built-in presets</h2>
        <ul className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
          {system.map((t) => (
            <li key={t.id}>
              <Card className="h-full">
                <CardHeader>
                  <CardTitle>{t.name}</CardTitle>
                  {descriptions.get(t.key) ? <CardDescription>{descriptions.get(t.key)}</CardDescription> : null}
                </CardHeader>
                <CardContent className="space-y-4">
                  <CaptionPreview text="Five stars on the bridge" style={t.style} heightPx={360} />
                  <StyleFacts style={t.style} />
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
