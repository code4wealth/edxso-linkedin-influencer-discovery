"use client";

import { useId, useState } from "react";
import Image from "next/image";
import { motion } from "framer-motion";
import { Fingerprint, GitBranch, ShieldCheck, Sparkles } from "lucide-react";
import type { SourceLabel } from "./api-client";
import { useReducedMotion } from "./discovery";

export function HeroArtwork() {
  const reduced = useReducedMotion();
  const id = useId();
  const gradient = `${id}-wash`;
  const grid = `${id}-grid`;
  const floating = (delay: number) => reduced ? {} : {
    animate: { y: [-4, 4, -4] },
    transition: { duration: 3.8, delay, repeat: 1, ease: "easeInOut" as const },
  };

  return <svg className="editorial-art" viewBox="0 0 1440 450" fill="none" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <linearGradient id={gradient} x1="0" y1="0" x2="1440" y2="450" gradientUnits="userSpaceOnUse">
        <stop stopColor="#F0FDFA" /><stop offset="1" stopColor="#CCFBF1" />
      </linearGradient>
      <pattern id={grid} width="36" height="36" patternUnits="userSpaceOnUse">
        <path d="M36 0H0v36" stroke="#0D9488" strokeOpacity=".10" />
      </pattern>
    </defs>
    <path d="M0 0h1440v450H0z" fill={`url(#${gradient})`} />
    <path d="M654 0h786v450H654z" fill={`url(#${grid})`} />
    <ellipse cx="1080" cy="226" rx="267" ry="161" fill="#E4FAF3" />
    <path d="M763 193h90l82-65m148 39 95-55h121m-62 110 95 55h61M820 306h-65m493 72h70" stroke="#49998C" strokeOpacity=".55" strokeWidth="2" strokeDasharray="4 7" />
    <path d="M877 309h383m-363 20h341m-326 19h301" stroke="#91CABE" strokeOpacity=".5" />
    <ellipse cx="1061" cy="373" rx="240" ry="20" fill="#0D9488" opacity=".10" />

    <g stroke="#143B40" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
      <path d="M865 315h-28v49m77-43h22v43m233-41h-23v41m111-48h25v48" stroke="#6C9B98" />
      <path d="M861 315v-59c0-17 15-34 37-35 21 0 36 11 42 31l7 64z" fill="#D9974E" />
      <path d="M870 190c-3-22 10-38 29-39 21-1 36 17 32 40l-7 34h-44z" fill="#233544" />
      <path d="M880 180c11-2 18-7 24-14 5 8 11 12 19 14v23c-1 13-10 20-21 20-12 0-21-8-22-20z" fill="#A95B41" />
      <path d="M897 198h1m16 0h1m-15 11c3 3 7 3 10 0" />
      <path d="m877 260 18 36 43-9 7 12-59 17-24-35" fill="#D9974E" />
      <path d="m936 288 16-7c6-2 12 6 7 10l-15 9" fill="#A95B41" />

      <path d="M946 287v-36c0-22 20-43 49-43 26 0 46 16 51 41l8 38z" fill="#17867C" />
      <path d="m978 212 17 14 17-14m-17 14v47" />
      <path d="M969 174c-2-19 9-32 28-32 18 0 29 12 28 28l-6 14-50 3z" fill="#253546" />
      <path d="M974 168c12 1 26-3 32-12 1 8 6 12 14 17l-2 15c-2 13-10 21-21 21-12 0-21-11-22-24z" fill="#E1AA88" />
      <path d="M983 181h2m21 0h2m-15 12c2 3 6 3 9 0" />
      <path d="m951 251 13 32 33-2m35-34-10 34h-21" />

      <path d="M1061 284v-39c0-21 18-39 42-39 23 0 41 15 46 36l11 43z" fill="#B1DBD5" />
      <path d="m1091 211 14 15 14-13m-14 13 4 44" />
      <path d="M1079 179c-3-20 9-35 26-36 20-2 34 14 29 35l-6 16h-44z" fill="#E5ECEA" />
      <path d="M1085 171c10 1 19-3 27-11 2 7 7 11 16 13l-2 17c-2 13-11 21-21 20-11 0-19-9-20-22z" fill="#EDC4A5" />
      <path d="M1088 180h11v8h-11zm21 0h11v8h-11zm-10 3h10m-9 13c3 2 6 2 9 0" />
      <path d="m1068 247-11 28 26 6m57-27 14 26-25 6" />

      <path d="M1181 323v-61c0-21 18-39 43-39 25 0 44 19 43 43l-1 59z" fill="#3F6E9C" />
      <path d="M1199 203c-9-9-8-32 4-42 11-10 31-10 42 0 11 10 9 19 4 32l-9 20z" fill="#213743" />
      <path d="M1203 181c14 2 25-4 29-13 2 8 6 13 12 17v14c-1 14-10 23-22 23-11 0-20-9-20-23z" fill="#C67F62" />
      <path d="M1208 194h2m20 0h2m-18 12c4 3 7 3 11 0" />
      <path d="m1199 250-18 35-32-7-4 13 45 13 29-37" fill="#3F6E9C" />
      <path d="m1151 279-14-4c-7-2-10 5-5 10l14 6" fill="#C67F62" />

      <path d="M871 300h392l14 12H853z" fill="#DBF7F0" />
      <path d="M854 312h422v8H854z" fill="#76B4AC" />
      <path d="m890 320-10 51m350-51 12 51" strokeWidth="5" />
      <path d="M967 273h52l9 27h-54z" fill="#EAF9F8" /><path d="M993 287h7" />
      <path d="m1082 297 8-26h53l-7 26z" fill="#D0ECE8" /><path d="M1107 284h8" />
    </g>

    <g transform="translate(769 102)"><motion.g {...floating(0)}>
      <rect x="4" y="5" width="127" height="77" rx="12" fill="#0D9488" opacity=".12" />
      <rect width="127" height="77" rx="12" fill="#FFF" stroke="#9BD9CE" />
      <path d="M12 19h25m-25 40h44m-44 7h29" stroke="#A6C7C5" strokeWidth="3" strokeLinecap="round" />
      <path d="m77 22 33 8-20 25-18-12 5-21Zm13 33 20-25" stroke="#549E96" strokeWidth="1.5" />
      <circle cx="77" cy="22" r="5" fill="#0D9488" /><circle cx="110" cy="30" r="5" fill="#F59E0B" />
      <circle cx="90" cy="55" r="6" fill="#0D9488" /><circle cx="72" cy="43" r="4" fill="#5BD0BA" />
      <path d="M17 51h31V35H17zm-4-16 20-12 19 12H13zm15 16V39h9v12" fill="#B4E7DD" stroke="#157A70" strokeLinejoin="round" />
    </motion.g></g>
    <g transform="translate(1205 84)"><motion.g {...floating(0.35)}>
      <rect x="4" y="5" width="151" height="70" rx="12" fill="#0D9488" opacity=".12" />
      <rect width="151" height="70" rx="12" fill="#FFF" stroke="#9BD9CE" />
      <circle cx="30" cy="34" r="18" fill="#DCF8EE" stroke="#0D9488" strokeWidth="3" strokeDasharray="87 113" transform="rotate(-90 30 34)" />
      <circle cx="30" cy="29" r="5" fill="#158578" /><path d="M21 43a9 9 0 0 1 18 0" fill="#158578" />
      <path d="M59 22h31m-31 9h21m-21 20h78" stroke="#A6C7C5" strokeWidth="3" strokeLinecap="round" />
      <path d="M101 48V37h7v11m4 0V27h7v21m4 0V19h7v29" fill="#38BFA7" />
    </motion.g></g>
    <g transform="translate(1298 235)"><motion.g {...floating(0.7)}>
      <rect x="4" y="5" width="107" height="71" rx="12" fill="#0D9488" opacity=".12" />
      <rect width="107" height="71" rx="12" fill="#FFF" stroke="#9BD9CE" />
      <path d="M18 54h71M19 42l19-6 17 8 19-18 14-6" stroke="#0D9488" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="88" cy="20" r="4" fill="#F59E0B" /><path d="M18 17h22m-22 8h11" stroke="#9DBFBC" strokeWidth="3" strokeLinecap="round" />
    </motion.g></g>
    <path d="M759 228v14m-7-7h14m621-73v13m-6-6h12m-83 187v13m-6-7h12" stroke="#D18715" strokeWidth="2" strokeLinecap="round" />
  </svg>;
}

export function HeroBannerHeader({ source }: { source: SourceLabel }) {
  const [failed, setFailed] = useState(false);
  const reduced = useReducedMotion();
  return <motion.section className="editorial-hero" data-enter aria-labelledby="hero-title"
    initial={false} animate={reduced ? { opacity: 1, y: 0 } : { opacity: [0.78, 1], y: [10, 0] }} transition={{ duration: reduced ? 0 : 0.45 }}>
    {failed ? <HeroArtwork /> : <Image className="editorial-art" src="/hero-edxso-banner.png" alt="" width={2160} height={675} unoptimized preload onError={() => setFailed(true)} />}
    <div className="editorial-content">
      <div className="editorial-labels"><span className="editorial-eyebrow"><Sparkles size={12} /> EDXSO AI <span aria-hidden="true">•</span> K–12 ECOSYSTEM INTELLIGENCE</span>
      {source !== "COMPLIANT_API" && <span className="editorial-source">{source === "LABELED_TEST_DATASET" ? "Synthetic test mode" : "Supplied snapshot"}</span>}</div>
      <h1 id="hero-title">Discover K–12 School Decision-Makers From Live LinkedIn Conversations</h1>
      <p>Phrase-driven post discovery, cross-post commenter deduplication, and AI persona ranking with full traceability.</p>
      <ul className="editorial-pills">
        <li><ShieldCheck size={13} /> Zero-Scraping Compliant</li>
        <li><GitBranch size={13} /> 6-Stage AI Pipeline</li>
        <li><Fingerprint size={13} /> CSV &amp; JSON Traceability</li>
      </ul>
    </div>
  </motion.section>;
}
