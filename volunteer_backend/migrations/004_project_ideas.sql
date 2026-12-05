-- 1. users.role шектеуіне 'initiator' рөлін қосу
ALTER TABLE public.users
    DROP CONSTRAINT IF EXISTS users_role_check;

ALTER TABLE public.users
    ADD CONSTRAINT users_role_check
    CHECK (((role)::text = ANY ((ARRAY['volunteer'::character varying, 'organizer'::character varying, 'initiator'::character varying, 'admin'::character varying])::text[])));

-- 2-идеялар 
CREATE TABLE IF NOT EXISTS public.project_ideas (
    idea_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    author_id integer NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    title varchar(150) NOT NULL CHECK (length(trim(title)) > 0),
    description text NOT NULL CHECK (length(trim(description)) > 0),
    category varchar(50) NOT NULL DEFAULT 'General',
    city varchar(100) NOT NULL DEFAULT 'Almaty',
    suggested_start timestamp without time zone,
    suggested_end timestamp without time zone,
    suggested_capacity integer NOT NULL DEFAULT 10 CHECK (suggested_capacity > 0),
    status varchar(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'adopted', 'rejected')),
    rejection_reason text,
    votes_count integer NOT NULL DEFAULT 0 CHECK (votes_count >= 0),
    adopted_by_organizer_id integer REFERENCES public.users(user_id) ON DELETE SET NULL,
    created_project_id integer REFERENCES public.projects(project_id) ON DELETE SET NULL,
    created_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3-дауыстар кестесі (бір адам бір идеяға 1 рет қана дауыс бере алады)
CREATE TABLE IF NOT EXISTS public.idea_votes (
    vote_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    idea_id integer NOT NULL REFERENCES public.project_ideas(idea_id) ON DELETE CASCADE,
    user_id integer NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
    created_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_idea_votes_user_idea UNIQUE (idea_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_project_ideas_status ON public.project_ideas(status);
CREATE INDEX IF NOT EXISTS idx_project_ideas_votes ON public.project_ideas(votes_count DESC);
CREATE INDEX IF NOT EXISTS idx_idea_votes_idea ON public.idea_votes(idea_id);

-- 4-дауыс санын автоматом жаңартатын триггер
CREATE OR REPLACE FUNCTION public.sync_idea_votes_count() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE public.project_ideas
        SET votes_count = votes_count + 1
        WHERE idea_id = NEW.idea_id;
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE public.project_ideas
        SET votes_count = GREATEST(votes_count - 1, 0)
        WHERE idea_id = OLD.idea_id;
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_idea_votes_count ON public.idea_votes;

CREATE TRIGGER trg_sync_idea_votes_count
AFTER INSERT OR DELETE ON public.idea_votes
FOR EACH ROW EXECUTE FUNCTION public.sync_idea_votes_count();

-- Initiators have a personal profile like volunteers
INSERT INTO volunteer_profiles (user_id)
SELECT user_id FROM users WHERE role = 'initiator'
ON CONFLICT DO NOTHING;
