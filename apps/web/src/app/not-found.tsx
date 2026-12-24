import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="mx-auto grid max-w-md gap-4 px-4 py-24">
      <h1 className="text-3xl font-slate">There is nothing at this address</h1>
      <p className="text-muted-foreground">The link may be wrong or out of date.</p>
      <Button asChild className="justify-self-start">
        <Link href="/">See your videos</Link>
      </Button>
    </main>
  );
}
