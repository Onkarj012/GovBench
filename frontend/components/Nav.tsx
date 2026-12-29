import Link from "next/link";

const NAV = [
  { href: "/#govbench",    label: "GovBench"    },
  { href: "/customs",      label: "Customs Desk" },
  { href: "/methodology",  label: "Methodology" },
  { href: "/blog",         label: "Blog"        },
  { href: "/docs",         label: "Docs"        },
  { href: "https://github.com/Onkarj012/hotseat", label: "GitHub", external: true },
];

export default function Nav({ active }: { active?: string }) {
  return (
    <header className="sticky top-0 z-10 h-14 border-b border-border bg-background flex items-center px-4">
      <Link href="/"
        className="text-[20px] font-semibold tracking-[-0.02em] leading-none text-foreground mr-6">
        Hotseat
      </Link>
      <nav className="flex items-center flex-1 min-w-0 gap-1 overflow-x-auto">
        {NAV.map(({ href, label, external }) => (
          <a key={href} href={href}
            target={external ? "_blank" : undefined}
            rel={external ? "noopener noreferrer" : undefined}
            className={`px-3 h-9 inline-flex items-center whitespace-nowrap text-sm transition-colors
              ${active === label
                ? "text-foreground"
                : "text-muted-foreground hover:text-foreground"}`}>
            {label}
          </a>
        ))}
      </nav>
    </header>
  );
}
