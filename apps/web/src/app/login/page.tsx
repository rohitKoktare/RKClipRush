import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { Brand } from "@/components/layout/brand";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getSupabaseConfig } from "@/lib/env";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  const configured = getSupabaseConfig() !== null;
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-8 px-4">
      <Brand />
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Sign in</CardTitle>
          <CardDescription>We&apos;ll email you a magic link. No password needed.</CardDescription>
        </CardHeader>
        <CardContent>
          {configured ? (
            // LoginForm reads ?next= and ?error= from the URL, which is request data.
            <Suspense>
              <LoginForm />
            </Suspense>
          ) : (
            <p className="text-sm text-muted-foreground">
              Supabase is not configured, so the app runs in demo mode without accounts.{" "}
              <Link href="/" className="text-violet-300 hover:underline">
                Continue to the dashboard
              </Link>
              .
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
