import type { Metadata } from "next";
import { CaptionPreview } from "@/components/captions/caption-preview";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CAPTION_PRESETS } from "@/lib/captions/presets";

export const metadata: Metadata = { title: "Caption Templates" };

export default function CaptionTemplatesPage() {
  return (
    <>
      <PageHeader
        title="Caption templates"
        description="System presets available to every clip. Custom workspace templates arrive with the caption editor (Module F)."
      />
      <ul className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {CAPTION_PRESETS.map((preset) => (
          <li key={preset.key}>
            <Card className="h-full">
              <CardHeader>
                <CardTitle>{preset.name}</CardTitle>
                <CardDescription>{preset.description}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <CaptionPreview text="Five stars on the bridge" style={preset.style} heightPx={360} />
                <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                  <dt className="text-muted-foreground">Size</dt>
                  <dd>{preset.style.fontSize}px</dd>
                  <dt className="text-muted-foreground">Position</dt>
                  <dd className="capitalize">{preset.style.position}</dd>
                  <dt className="text-muted-foreground">Animation</dt>
                  <dd className="capitalize">{preset.style.animation}</dd>
                  <dt className="text-muted-foreground">Outline</dt>
                  <dd>{preset.style.outlineWidth}px</dd>
                </dl>
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>
    </>
  );
}
