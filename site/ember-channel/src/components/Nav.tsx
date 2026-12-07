import { forwardRef } from "react";
import { CONTENT } from "../content";
import styles from "./Nav.module.css";

export const Nav = forwardRef<HTMLElement>(function Nav(_props, ref) {
  return (
    <nav className={styles.nav} aria-label="Parc Fermé destinations" ref={ref}>
      <a className={styles.brand} href={CONTENT.nav[0].href}>{CONTENT.brand}</a>
      <div className={styles.pill}>
        {CONTENT.nav.map((item) => <a key={item.label} href={item.href}>{item.label}</a>)}
      </div>
      <button className={styles.menu} type="button">menu</button>
    </nav>
  );
});
