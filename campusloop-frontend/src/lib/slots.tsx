import { Heart, Repeat, Sparkles, Wallet, Zap } from "lucide-react";

/** Badge for each of the 4 pick slots. */
export const SLOT: Record<string, { label: string; icon: React.ReactNode; cls: string }> = {
  favourite: { label: "USUAL FAVOURITE", icon: <Heart size={12} strokeWidth={2.5} />, cls: "pill-o" },
  similar: { label: "SIMILAR PICK", icon: <Repeat size={12} strokeWidth={2.5} />, cls: "pill-o" },
  budget: { label: "BUDGET PICK", icon: <Wallet size={12} strokeWidth={2.5} />, cls: "pill-g" },
  new: { label: "SOMETHING NEW", icon: <Sparkles size={12} strokeWidth={2.5} />, cls: "pill-o" },
  deal: { label: "FLASH DEAL", icon: <Zap size={12} strokeWidth={2.5} />, cls: "pill-r" },
};
