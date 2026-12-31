import { Link } from "react-router";

import { GAMES_ADDRESS } from "../../../lib/leagueAddresses";
import quiz from "../plQuiz/PlQuiz.module.css";

/** The game's top row: the way back to the games, its name, and the points so far. */
export function CaptainTop({ back, name, score }: { back: string; name: string; score: string }) {
  return (
    <div className={quiz.top}>
      <Link to={GAMES_ADDRESS} className={quiz.back}>
        <span aria-hidden="true">‹</span>
        {back}
      </Link>
      <h1 className={quiz.name}>{name}</h1>
      <span className={quiz.score}>{score}</span>
    </div>
  );
}
