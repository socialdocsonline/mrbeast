import { motion } from "framer-motion";

// Springy staggered entrance + lift-and-scale on hover (the reel's feel).
const container = { hidden: {}, show: { transition: { staggerChildren: 0.09, delayChildren: 0.05 } } };
const item = {
  hidden: { opacity: 0, y: 28, scale: 0.94 },
  show: { opacity: 1, y: 0, scale: 1, transition: { type: "spring", stiffness: 280, damping: 20 } },
};

export function Stagger({ children, className, style }) {
  return (
    <motion.div className={className} style={style} variants={container} initial="hidden" animate="show">
      {children}
    </motion.div>
  );
}

export function Item({ children, className, style }) {
  return (
    <motion.div
      className={className}
      style={{ ...style, willChange: "transform" }}
      variants={item}
      whileHover={{ y: -8, scale: 1.025, transition: { type: "spring", stiffness: 400, damping: 16 } }}
      whileTap={{ scale: 0.99 }}
    >
      {children}
    </motion.div>
  );
}
