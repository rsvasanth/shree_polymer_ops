# UX Design Guidelines: Shree Polymer MES

These guidelines define the "Visual Language" for the `shree_polymer_console` to ensure consistency, speed, and a premium feel.

## 1. Design Philosophy
*   **Operator-Centric**: High contrast, large hit areas (for gloved fingers), and minimal text.
*   **Information Density**: Prioritize "Next Action" prominently. Secondary data should be tucked into collapsible cards.
*   **Feedback Loops**: Use subtle animations (micro-interactions) to confirm successful scans.

## 2. Visual Tokens
### Colors
*   **Primary (Brand)**: Deep Sapphire (`#0F172A`)
*   **Success**: Emerald Pulse (`#10B981`)
*   **Warning**: Amber Warning (`#F59E0B`)
*   **Danger/Error**: Crimson Alert (`#EF4444`)

### Typography
*   **Body**: `Inter` (Optimized for readability).
*   **Numbers/Barcodes**: `JetBrains Mono` (Zero-ambiguity for character differentiation).

## 3. Component Standards
*   **The Scan-Bar**: Always located at the bottom of the screen. Focus must return here automatically after every action.
*   **State Indicators**:
    *   **Online**: Subtle Pulsing Green Dot.
    *   **Offline**: Solid Amber Dot with "Queued Transcripts" count.
*   **Toasts**: Only for "Critical Errors". Routine successes should use unobtrusive in-line checkmarks.

## 4. Derived from Analysis
*   **Inspiration**: Dark mode interfaces with high functional contrast.
*   **Clarity**: Avoid "Modals over Modals". Use slide-over panels or stack-based navigation.
