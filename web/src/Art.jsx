import React from "react";
import { Utensils } from "lucide-react";
import { photo } from "./catalogue";

export function DishArt({ dish }) {
  const index = photo(dish);
  return index < 0 ? (
    <div className="fallback">
      <Utensils size={32} />
      {dish.restaurant.cuisine}
    </div>
  ) : (
    <div
      className="photo"
      style={{
        "--x": (index % 3) * -100 + "%",
        "--y": Math.floor(index / 3) * -100 + "%",
      }}
    />
  );
}

export function Logo() {
  return (
    <svg
      width="46"
      height="46"
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M7 25Q3 25 5 31Q8 49 23 53L22 56Q22 59 27 59H39Q43 59 42 56L41 53Q55 48 58 31Q60 25 55 25Z"
        fill="currentColor"
      />
      <g stroke="white" strokeWidth="3.4" strokeLinecap="round">
        <path d="M21 35v3m20-3v3m-14 4q4 5 9 0" />
      </g>
      <path
        d="M30 1Q32 13 42 13Q32 15 30 24Q28 15 18 13Q28 11 30 1M47 8Q48 15 55 16Q48 17 47 23Q46 17 40 16Q46 15 47 8M14 14Q15 18 19 19Q15 20 14 24Q13 20 9 19Q13 18 14 14"
        fill="currentColor"
      />
    </svg>
  );
}

export function Doodles() {
  return (
    <svg
      className="doodles"
      preserveAspectRatio="xMidYMid slice"
      viewBox="0 0 1480 400"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <defs>
        <path id="spark" d="M0-17Q2-1 14 0Q2 2 0 17Q-2 1-14 0Q-2-2 0-17Z" />
        <g id="leaf">
          <path d="M0 0Q35-15 48 21Q11 34 0 0M-6-3q22 16 43 19m-9-4-7-9M17 9l-6 5" />
        </g>
        <g id="chili">
          <path d="M0 0C35 21 57-28 74-11S40 33 0 0Z M65-14l1 8 7-1 1 7 6-6M75-11Q82-23 93-18M50 8l8-5" />
        </g>
      </defs>
      <g transform="translate(0 137) rotate(-12 100 100)">
        <ellipse cx="98" cy="97" rx="106" ry="29" />
        <path d="M-8 97Q3 185 97 192Q183 189 204 97M1 127Q98 173 193 126M55 184q-6 11 3 14q36 10 79 0q7-2 4-15" />
        <path d="M6 99q6-24 29-16q13-28 40-16q9-25 42-11q16-2 32 16q34-8 40 31 M25 109q8-33 41-27q9-20 34-9q35-18 41 6q28-2 34 27M41 116q-1-22 21-22t31 17m-36 7q6-20 26-6M99 116q5-37 49-23q11 3 12 20M115 114q0-14 23-9" />
        <path d="M127 68L215-45l6 4-87 112M109 59l65-124 7 5-65 123" />
        <path d="M35 53q-16-17 1-28t-2-26M65 42Q45 27 62 9T65-29M86 36q-8-7 1-19M34 153l6 8m4-5 7 9m4-6 7 8" />
      </g>
      <use href="#leaf" transform="translate(117 45) rotate(-35)" />
      <use href="#spark" x="263" y="181" />
      <use href="#chili" transform="translate(210 344) rotate(-19)" />
      <use href="#spark" x="72" y="345" />
      <g transform="translate(1320 63) rotate(20 80 82)">
        <path d="M-12 128Q-13 81 4 53L99 5Q131-7 159 32Q206 86 174 118L78 175Q17 182-12 128Z" />
        <ellipse
          cx="41"
          cy="117"
          rx="43"
          ry="69"
          transform="rotate(-34 41 117)"
        />
        <path d="M3 65q49-2 79 63q11 21 0 37M-2 73q22-4 41 18l-11 7 7 8-10 7-11-9-8 4-12-9M45 103l14 7 3 12 12 10-3 16-12-6-6-14-14-7Z M4 116l9-2 9 7 4 16-12 2M31 144l13-6 7 9-10 9M63 56l54-30M81 64l14-7m8-5 26-14M106 100l41-21M121 107l16-8M111 133l42-23M42 44l33-17" />
      </g>
      <use href="#chili" transform="translate(1170 93) rotate(-27)" />
      <use href="#spark" x="1400" y="57" />
      <use href="#spark" x="1250" y="211" />
      <use href="#leaf" transform="translate(1243 347) rotate(-57)" />
      <use href="#leaf" transform="translate(1245 347) rotate(-104)" />
      <path d="M1172 288l8-6m1 17 10-4m-7 19 9 1M275 74l15 8m-20 7 10 9m13-39 7 11" />
    </svg>
  );
}
